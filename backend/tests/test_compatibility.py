import json
from types import SimpleNamespace

import httpx
import pytest
from agents.exceptions import MaxTurnsExceeded
from fastapi.testclient import TestClient

from backend.app.compatibility import agent, providers
from backend.app.main import app

URL = "/api/analysis/compatibility"
CV = "Built services in Python. English level A2. Contact: example@example.test"
JOB = "Python required. English B2 required. Degree preferred."
REQUIREMENTS = [
    {
        "requirement": "Python",
        "category": "technical_skills",
        "priority": "required",
        "status": "met",
        "job_evidence": "Python required.",
        "cv_evidence": "Built services in Python.",
    },
    {
        "requirement": "English B2",
        "category": "languages",
        "priority": "required",
        "status": "not_met",
        "job_evidence": "English B2 required.",
        "cv_evidence": "English level A2.",
    },
    {
        "requirement": "Degree",
        "category": "education",
        "priority": "preferred",
        "status": "unknown",
        "job_evidence": "Degree preferred.",
        "cv_evidence": "",
    },
]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(providers, "dotenv_values", lambda *args, **kwargs: {})
    monkeypatch.setenv("COMPATIBILITY_PROVIDER", "ollama")
    monkeypatch.setenv("COMPATIBILITY_MODEL", "synthetic-model")
    for key in ("GROQ_FREE_TIER_CONFIRMED", "GEMINI_FREE_TIER_CONFIRMED",
                "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    def reject_network(*args, **kwargs):
        pytest.fail("A real provider client was requested.")

    monkeypatch.setattr(providers, "AsyncClient", reject_network)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def mock_provider(monkeypatch):
    def install(handler):
        def client_factory(**kwargs):
            return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(providers, "AsyncClient", client_factory)

    return install


def assessment(requirements):
    return {
        "requirements": requirements,
        "strengths": ["Python service development"],
        "recommendations": ["Verify education"],
        "summary": "Python is supported and the stated English level is below B2.",
    }


def completion(content):
    return httpx.Response(200, json={
        "id": "test-completion",
        "object": "chat.completion",
        "created": 1,
        "model": "synthetic-model",
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": content},
            "finish_reason": "stop",
        }],
    })


def post(client, **fields):
    return client.post(URL, json={"cv_text": CV, "job_description": JOB, **fields})


def enable_hosted(monkeypatch, provider, model):
    monkeypatch.setenv("COMPATIBILITY_PROVIDER", provider)
    monkeypatch.setenv("COMPATIBILITY_MODEL", model)
    monkeypatch.setenv(f"{provider.upper()}_FREE_TIER_CONFIRMED", "1")
    monkeypatch.setenv(f"{provider.upper()}_API_KEY", "synthetic-key")


@pytest.mark.parametrize(("provider", "model", "host"), [
    ("ollama", "synthetic-model", "127.0.0.1"),
    ("groq", "openai/gpt-oss-20b", "api.groq.com"),
    ("gemini", "synthetic-model", "generativelanguage.googleapis.com"),
])
def test_sdk_structured_request_and_scores(
    client, mock_provider, monkeypatch, provider, model, host
):
    consent = None
    if provider != "ollama":
        enable_hosted(monkeypatch, provider, model)
        consent = provider
    calls = []

    def respond(request):
        calls.append(request)
        body = json.loads(request.content)
        assert request.url.host == host
        assert request.url.path.endswith("/chat/completions")
        assert body["model"] == model
        assert not body.get("tools")
        assert not body.get("stream")
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["strict"]
        schema = body["response_format"]["json_schema"]["schema"]
        assert set(schema["required"]) == set(assessment([]))
        if provider == "groq":
            assert set(body) == {
                "model", "messages", "response_format", "include_reasoning", "reasoning_effort",
                "max_completion_tokens",
            }
            assert body["include_reasoning"] is False
            assert body["reasoning_effort"] == "low"
            assert body["max_completion_tokens"] == 3072
            assert all("name" not in message for message in body["messages"])
            assert schema["additionalProperties"] is False
            requirement_schema = schema["$defs"]["Requirement"]
            assert requirement_schema["additionalProperties"] is False
            assert set(requirement_schema["required"]) == set(REQUIREMENTS[0])
        if provider != "ollama":
            assert "example@example.test" not in request.content.decode()
        duplicate = {**REQUIREMENTS[0], "requirement": "  PYTHON. ", "priority": "preferred"}
        return completion(json.dumps(assessment([*REQUIREMENTS, duplicate])))

    mock_provider(respond)
    response = post(client, consent_to_share_with=consent)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert len(calls) == 1
    result = response.json()
    assert result["provider"] == provider
    assert result["model"] == model
    assert result["execution_time_ms"] >= 0
    assert result["requirements"] == REQUIREMENTS
    assert result["compatibility_score"] == 61.54
    assert result["evidence_coverage_score"] == 76.92
    assert result["unmet_required_requirements"] == [REQUIREMENTS[1]]


def test_hosted_disabled_by_default(client, monkeypatch):
    monkeypatch.setenv("COMPATIBILITY_PROVIDER", "groq")
    monkeypatch.setenv("COMPATIBILITY_MODEL", "openai/gpt-oss-20b")
    assert post(client, consent_to_share_with="groq").status_code == 503


@pytest.mark.parametrize("consent", [None, "gemini"])
def test_hosted_requires_provider_specific_consent(client, monkeypatch, consent):
    enable_hosted(monkeypatch, "groq", "openai/gpt-oss-20b")
    assert post(client, consent_to_share_with=consent).status_code == 403


def test_missing_credentials(client, monkeypatch):
    enable_hosted(monkeypatch, "groq", "openai/gpt-oss-20b")
    monkeypatch.delenv("GROQ_API_KEY")
    assert post(client, consent_to_share_with="groq").status_code == 503


def test_groq_rejects_non_allowlisted_model(client, monkeypatch):
    enable_hosted(monkeypatch, "groq", "unverified-model")
    assert post(client, consent_to_share_with="groq").status_code == 503


@pytest.mark.parametrize(("result", "reason"), [
    ("invalid JSON", "output_schema_invalid"),
    ("{}", "output_schema_invalid"),
    (json.dumps(assessment([{**REQUIREMENTS[0], "cv_evidence": "Invented"}])),
     "cv_evidence_unverified"),
    (json.dumps(assessment([{**REQUIREMENTS[0], "job_evidence": "Invented"}])),
     "job_evidence_unverified"),
    (json.dumps(assessment([{**REQUIREMENTS[0], "requirement": " "}])),
     "requirement_name_empty"),
    (json.dumps({**assessment([]), "summary": " "}), "summary_empty"),
    (json.dumps(assessment([REQUIREMENTS[0], {**REQUIREMENTS[0], "status": "unknown"}])),
     "duplicate_conflict"),
])
def test_invalid_model_output(client, mock_provider, caplog, result, reason):
    mock_provider(lambda request: completion(result))
    response = post(client)
    assert response.status_code == 502
    assert "Invented" not in response.text
    assert f"reason={reason}" in caplog.text
    assert "Invented" not in caplog.text


def test_pdf_typography_and_wrapping_quotes_are_accepted(client, mock_provider):
    row = {
        **REQUIREMENTS[0],
        "job_evidence": "“Python required.”",
        "cv_evidence": "\"Built client’s Python based service.\"",
    }
    mock_provider(lambda request: completion(json.dumps(assessment([row]))))
    response = post(
        client,
        cv_text="Built client's Python\nbased service.",
        job_description="Python required.",
    )
    assert response.status_code == 200
    assert response.json()["compatibility_score"] == 100


def test_evidence_inside_another_word_is_rejected(client, mock_provider, caplog):
    row = {**REQUIREMENTS[0], "cv_evidence": "Python"}
    mock_provider(lambda request: completion(json.dumps(assessment([row]))))
    assert post(client, cv_text="Worked with Pythonista.").status_code == 502
    assert "reason=cv_evidence_unverified" in caplog.text


@pytest.mark.parametrize("reason", ["output_missing", "turn_limit_exceeded"])
def test_other_assessment_failures(client, mock_provider, monkeypatch, caplog, reason):
    async def run(*args, **kwargs):
        if reason == "turn_limit_exceeded":
            raise MaxTurnsExceeded("Synthetic limit")
        return SimpleNamespace(final_output=None)

    mock_provider(lambda request: pytest.fail("No provider request was expected."))
    monkeypatch.setattr(agent.Runner, "run", run)
    assert post(client).status_code == 502
    assert f"reason={reason}" in caplog.text


def test_no_applicable_categories(client, mock_provider):
    mock_provider(lambda request: completion(json.dumps(assessment([]))))
    result = post(client).json()
    assert result["compatibility_score"] == 0
    assert result["evidence_coverage_score"] == 0


def test_unknown_requirements_reduce_coverage_within_a_category(client, mock_provider):
    duplicate = {**REQUIREMENTS[0], "priority": "preferred"}
    unknown = {
        **REQUIREMENTS[0],
        "requirement": "SQL",
        "status": "unknown",
        "job_evidence": "SQL required.",
        "cv_evidence": "",
    }
    mock_provider(lambda request: completion(json.dumps(assessment([
        duplicate, REQUIREMENTS[0], unknown,
    ]))))
    response = post(client, job_description="Python required. SQL required.")
    assert response.status_code == 200
    result = response.json()
    assert result["compatibility_score"] == 50
    assert result["evidence_coverage_score"] == 50
    assert result["requirements"][0]["priority"] == "required"
    assert result["unmet_required_requirements"] == []


def test_provider_rate_limit(client, mock_provider):
    mock_provider(lambda request: httpx.Response(429, json={"error": {"message": CV}}))
    response = post(client)
    assert response.status_code == 429
    assert CV not in response.text


def test_provider_timeout(client, mock_provider):
    def timeout(request):
        raise httpx.ReadTimeout("Synthetic timeout", request=request)

    mock_provider(timeout)
    assert post(client).status_code == 504


def test_validation_error_does_not_echo_input(client):
    response = post(client, consent_to_share_with=CV)
    assert response.status_code == 422
    assert CV not in response.text


@pytest.mark.parametrize(("status", "exception_type", "code", "logged_code"), [
    (400, "BadRequestError", "json_validate_failed", "json_validate_failed"),
    (401, "AuthenticationError", "invalid_api_key", "invalid_api_key"),
    (403, "PermissionDeniedError", "synthetic-key", "unrecognized"),
    (400, "BadRequestError", {"unexpected": "synthetic-key"}, "unrecognized"),
])
def test_safe_groq_diagnostics(
    client, mock_provider, monkeypatch, caplog, status, exception_type, code, logged_code
):
    enable_hosted(monkeypatch, "groq", "openai/gpt-oss-20b")
    monkeypatch.setenv("OPENAI_ORG_ID", "unrelated-org")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "unrelated-project")
    raw_error = "private upstream response including synthetic-key and " + CV

    def reject(request):
        assert "OpenAI-Organization" not in request.headers
        assert "OpenAI-Project" not in request.headers
        return httpx.Response(status, json={
            "error": {"message": raw_error, "code": code, "failed_generation": raw_error}
        })

    mock_provider(reject)
    response = post(client, consent_to_share_with="groq")

    assert response.status_code == 502
    assert response.json() == {"detail": "The configured provider could not complete the assessment."}
    assert f"exception_type={exception_type}" in caplog.text
    assert "provider=groq model='openai/gpt-oss-20b'" in caplog.text
    assert f"upstream_status={status}" in caplog.text
    assert f"upstream_code={logged_code}" in caplog.text
    assert "private upstream response" not in caplog.text
    assert "synthetic-key" not in caplog.text
    assert CV not in caplog.text
    assert JOB not in caplog.text
