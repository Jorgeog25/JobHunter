import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.api import jobs as jobs_api
from backend.app.api import workflows
from backend.app.compatibility import providers
from backend.app.compatibility.schemas import CompatibilityResponse, Requirement
from backend.app.jobs.adapters import AdzunaAdapter, JobicyAdapter
from backend.app.jobs import service as job_service
from backend.app.jobs.config import Sources
from backend.app.jobs.schemas import Job, SearchPreferences, SearchResponse
from backend.app.jobs.service import SearchService
from backend.app.main import app
from backend.app.workflows import job_hunt
from backend.app.workflows.budget import ModelRateGate

URL = "/api/workflows/job-hunt"
CV = "Built Python services. Contact: synthetic@example.test"
QUERY = "Remote Python jobs in Spain or jobs in Madrid"
PREFERENCES = {
    "keywords": ["python"], "countries": ["ES"], "city": "Madrid",
    "modalities": ["remote", "hybrid"], "experience": None, "max_age_days": None,
}
MODEL_CONFIG = providers.ProviderConfig("groq", "openai/gpt-oss-20b", "synthetic-key")


@pytest.fixture
def client(monkeypatch):
    async def reject_network(*args, **kwargs):
        pytest.fail("A real HTTP request was attempted.")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject_network)
    monkeypatch.setattr(job_hunt, "model_gate", ModelRateGate(hosted_interval=0))
    sources = Sources(
        jobicy=JobicyAdapter(), adzuna_enabled=True,
        adzuna=AdzunaAdapter("synthetic-id", "synthetic-key"), adzuna_daily_limit=10,
    )
    service = SearchService()
    monkeypatch.setattr(workflows, "shared_search_service", service)
    monkeypatch.setattr(jobs_api, "service", service)
    monkeypatch.setattr(workflows, "environment_settings", lambda: {})
    for api in (workflows, jobs_api):
        monkeypatch.setattr(api, "load_sources", lambda: sources)
        monkeypatch.setattr(api, "load_provider", lambda consent: MODEL_CONFIG)
    with TestClient(app) as test_client:
        yield test_client


def install_transport(monkeypatch, model, source):
    monkeypatch.setattr(providers, "AsyncClient", lambda **kwargs: httpx.AsyncClient(
        transport=httpx.MockTransport(model), **kwargs,
    ))
    monkeypatch.setattr(job_service, "AsyncClient", lambda **kwargs: httpx.AsyncClient(
        transport=httpx.MockTransport(source), **kwargs,
    ))


def completion(*, content=None, calls=None):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    return httpx.Response(200, json={
        "id": "test-run", "object": "chat.completion", "created": 1,
        "model": MODEL_CONFIG.model,
        "choices": [{
            "index": 0, "finish_reason": "tool_calls" if calls else "stop", "message": message,
        }],
    })


def job_search_completion(preferences=PREFERENCES):
    return completion(calls=[{
        "id": "search-1", "type": "function",
        "function": {"name": "search_jobs", "arguments": json.dumps({"preferences": preferences})},
    }])


def requirement(status="met"):
    return Requirement(
        requirement="Python", category="technical_skills", priority="required",
        status=status, cv_evidence="Built Python services.", job_evidence="Python required.",
    )


def output():
    row = requirement().model_dump(mode="json", exclude={"origin", "job_evidence", "cv_evidence"})
    return {"requirements": [row | {"job_id": "J1", "cv_id": "C1"}]}


def source_row(i, description="Python required."):
    return {
        "id": i, "url": f"https://jobicy.com/jobs/synthetic-{i}",
        "jobTitle": f"Python Engineer {i}", "companyName": "Example Studio", "jobGeo": "Europe",
        "jobDescription": description,
    }


def post(client, **fields):
    return client.post(URL, json={
        "cv_text": CV, "query": QUERY, "consent_to_share_with": "groq", **fields,
    })


def test_real_agent_paths_with_mocked_transport_share_cache_and_isolate_cv(client, monkeypatch):
    source_requests = []
    model_requests = []

    def source(request):
        assert "synthetic%40example" not in str(request.url)
        assert "Built" not in str(request.url)
        source_requests.append(request.url.host)
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 1, "results": [{
                "id": "ad-1", "title": "Python Engineer", "description": "Python required.",
                "redirect_url": "https://www.adzuna.es/details/123",
            }]})
        return httpx.Response(200, json={"jobs": [
            source_row(1, "<script>discard this</script><p>Python required.</p>"),
            source_row(2, "") | {"jobExcerpt": "Python required."},
            source_row(3, None), source_row(4),
        ]})

    def model(request):
        body = json.loads(request.content)
        model_requests.append(body)
        if "tools" in body:
            assert CV not in request.content.decode()
            return job_search_completion()
        assert "discard this" not in request.content.decode()
        assert "synthetic@example.test" not in request.content.decode()
        assert body["response_format"]["json_schema"]["strict"]
        return completion(content=json.dumps(output()))

    install_transport(monkeypatch, model, source)
    search = client.post("/api/jobs/search", json={"query": QUERY, "consent_to_share_with": "groq"})
    assert search.status_code == 200
    assert "description" not in search.json()["jobs"][0]
    source_requests.clear()
    model_requests.clear()

    response = post(client)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert source_requests == []
    assert len(model_requests) == 4
    assert data["metadata"]["model_calls"] == 4
    assert data["metadata"]["remaining_model_calls"] == 0
    assert data["metadata"]["concurrency"] == 1
    offers = data["offers"]
    assert [offer["status"] for offer in offers] == [
        "evaluated", "evaluated", "evaluated", "insufficient_description", "skipped",
    ]
    assert [offer["description_quality"] for offer in offers[:3]] == ["partial", "full", "partial"]
    assert offers[0]["warnings"] == ["partial_description"]
    assert offers[0]["job"]["source_url"] == "https://www.adzuna.es/details/123"
    assert offers[0]["job"]["attribution"] == "Adzuna"
    assert offers[-1]["compatibility"] is None
    assert offers[-1]["rank"] is None


def test_rate_limit_stops_pending_offers_and_keeps_success(client, monkeypatch):
    calls = []

    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(503)
        return httpx.Response(200, json={"jobs": [source_row(i) for i in range(3)]})

    def model(request):
        calls.append(request)
        if len(calls) == 1:
            return job_search_completion()
        if len(calls) == 2:
            return completion(content=json.dumps(output()))
        return httpx.Response(429, headers={"Retry-After": "30"}, json={"error": {"message": "quota"}})

    install_transport(monkeypatch, model, source)
    response = post(client)
    assert response.status_code == 200
    data = response.json()
    assert data["metadata"]["partial_failure"] is True
    assert data["metadata"]["stop_reason"] == "model_rate_limited"
    assert data["metadata"]["model_calls"] == 3
    assert data["metadata"]["remaining_model_calls"] == 1
    assert [offer["status"] for offer in data["offers"]] == ["evaluated", "failed", "skipped"]
    assert data["offers"][-1]["rank"] is None
    assert data["offers"][-1]["reason"] == "model_rate_limited"
    assert len(calls) == 3
    blocked = post(client)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["model_calls"] == 0
    assert len(calls) == 3


def test_retries_cannot_exceed_transport_budget(client, monkeypatch):
    calls = []
    openai_class = providers.AsyncOpenAI
    monkeypatch.setattr(providers, "AsyncOpenAI", lambda **kwargs: openai_class(
        **(kwargs | {"max_retries": 2}),
    ))

    def model(request):
        calls.append(request)
        if len(calls) == 1:
            return job_search_completion()
        return httpx.Response(500, headers={"Retry-After": "0.001"}, json={"error": {"message": "retry"}})

    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(1)]})

    install_transport(monkeypatch, model, source)
    response = post(client, max_offers=1)
    assert response.status_code == 200
    assert len(calls) == 2
    data = response.json()
    assert data["metadata"]["model_calls"] == 2
    assert data["metadata"]["remaining_model_calls"] == 0
    assert data["metadata"]["stop_reason"] == "model_budget_exhausted"
    assert data["offers"][0]["status"] == "failed"
    assert data["offers"][0]["compatibility"] is None


def test_workflow_deadline_preserves_finished_result(client, monkeypatch):
    model_calls = 0
    monkeypatch.setattr(job_hunt, "WORKFLOW_TIMEOUT_SECONDS", 0.5)

    async def model(request):
        nonlocal model_calls
        model_calls += 1
        if model_calls == 1:
            return job_search_completion()
        if model_calls == 2:
            return completion(content=json.dumps(output()))
        await asyncio.sleep(10)

    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(i) for i in range(3)]})

    install_transport(monkeypatch, model, source)
    response = post(client)
    assert response.status_code == 200
    result = response.json()
    assert result["metadata"]["stop_reason"] == "deadline_exceeded"
    assert model_calls == 3
    assert [offer["status"] for offer in result["offers"]] == ["evaluated", "failed", "skipped"]


def test_jobicy_inline_html_preserves_the_evidence_sent_to_the_model(client, monkeypatch):
    description = (
        "<template><template>hidden</template>still hidden</template>"
        "<ul><li>Require Type<strong>Script</strong>&amp; tests.</li>"
        "<li>Python<br>required.</li></ul>"
    )

    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(1, description)]})

    def model(request):
        body = json.loads(request.content)
        if "tools" in body:
            return job_search_completion()
        model_input = json.loads(body["messages"][-1]["content"])
        assert model_input == {
            "cv_passages": {"C1": "Built TypeScript tools.", "C2": "Contact: [redacted email]"},
            "job_passages": {"J1": "Require TypeScript& tests.", "J2": "Python required."},
        }
        row = output()["requirements"][0] | {"requirement": "TypeScript"}
        return completion(content=json.dumps(output() | {"requirements": [row]}))

    install_transport(monkeypatch, model, source)
    response = post(client, cv_text="Built TypeScript tools. Contact: synthetic@example.test")
    assert response.status_code == 200
    offer, = response.json()["offers"]
    assert offer["status"] == "evaluated"
    assert offer["assessment_reason"] is None
    assert offer["compatibility"]["requirements"][0]["job_evidence"] == "Require TypeScript& tests."


@pytest.mark.parametrize(("scenario", "expected"), [
    ("job_quote", "job_evidence_unverified"),
    ("cv_quote", "cv_evidence_unverified"),
    ("duplicate_conflict", "duplicate_conflict"),
    ("schema", "output_schema_invalid"),
])
def test_workflow_exposes_safe_assessment_reason_and_keeps_other_results(
    client, monkeypatch, caplog, scenario, expected,
):
    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [
            source_row(1, "Python required. First synthetic role."),
            source_row(2, "Python required. Second synthetic role."),
        ]})

    def model(request):
        body = json.loads(request.content)
        if "tools" in body:
            return job_search_completion()
        if "First synthetic role." not in request.content.decode():
            return completion(content=json.dumps(output()))
        row = output()["requirements"][0]
        if scenario == "job_quote":
            row["job_id"] = "Unverified synthetic marker."
        elif scenario == "cv_quote":
            row["cv_id"] = "Unverified synthetic marker."
        elif scenario == "schema":
            row["status"] = "Unverified synthetic marker."
        rows = [row]
        if scenario == "duplicate_conflict":
            rows.append(row | {"requirement": "Python :", "status": "not_met"})
        return completion(content=json.dumps(output() | {"requirements": rows}))

    install_transport(monkeypatch, model, source)
    response = post(client)
    assert response.status_code == 200
    data = response.json()
    success, failed = data["offers"]
    assert success["status"] == "evaluated"
    assert failed["status"] == "failed"
    assert failed["reason"] == "invalid_assessment"
    assert failed["assessment_reason"] == expected
    assert failed["compatibility"] is None
    assert failed["rank"] is None
    assert data["metadata"]["model_calls"] == 3
    assert data["metadata"]["partial_failure"]
    assert "Unverified synthetic marker" not in response.text + caplog.text
    assert CV not in caplog.text


@pytest.mark.parametrize(("upstream_code", "kind", "status"), [
    ("json_validate_failed", "structured_output_rejected", 400),
    ("context_length_exceeded", "input_limit", 400),
    ("synthetic-secret-code", "plan_or_permission", 403),
])
def test_workflow_provider_error_has_safe_diagnostics(
    client, monkeypatch, caplog, upstream_code, kind, status,
):
    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(1)]})

    def model(request):
        if "tools" in json.loads(request.content):
            return job_search_completion()
        return httpx.Response(status, json={"error": {
            "code": upstream_code, "message": CV, "failed_generation": "sensitive synthetic output",
        }})

    install_transport(monkeypatch, model, source)
    response = post(client)
    offer, = response.json()["offers"]
    assert offer["reason"] == "model_error"
    assert offer["provider_error"]["kind"] == kind
    assert offer["provider_error"]["upstream_status"] == status
    assert offer["provider_error"]["upstream_code"] == (
        "unrecognized" if status == 403 else upstream_code
    )
    assert "sensitive synthetic output" not in response.text + caplog.text
    assert "synthetic-secret-code" not in response.text + caplog.text
    assert CV not in response.text + caplog.text


def test_output_limit_is_reported_even_if_received_json_is_valid(client, monkeypatch):
    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(1)]})

    def model(request):
        body = json.loads(request.content)
        if "tools" in body:
            return job_search_completion()
        assert body["max_completion_tokens"] == 3072
        truncated = completion(content=json.dumps(output())).json()
        truncated["choices"][0]["finish_reason"] = "length"
        return httpx.Response(200, json=truncated)

    install_transport(monkeypatch, model, source)
    response = post(client)
    report = response.json()
    offer, = report["offers"]
    assert offer["assessment_reason"] == "output_limit_reached"
    assert offer["compatibility"] is None
    assert report["metadata"]["model_calls"] == 2


def test_verified_remote_eligibility_gets_priority_over_unknown(client, monkeypatch):
    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [
            source_row(1, "Python required. Unclear eligibility.") | {"jobGeo": "Check with recruiter"},
            source_row(2, "Python required. Eligible offer.") | {"jobGeo": "Spain and Germany"},
            source_row(3, "Python required. Excluded offer.") | {"jobGeo": "UK only"},
        ]})

    def model(request):
        body = json.loads(request.content)
        if "tools" in body:
            return job_search_completion()
        assert "Eligible offer." in request.content.decode()
        return completion(content=json.dumps(output()))

    install_transport(monkeypatch, model, source)
    response = post(client, max_offers=1)
    data = response.json()
    assert data["returned"] == 2
    assert data["geographic_rejections"] == 1
    assert data["metadata"]["model_calls"] == 2
    assert [(offer["job"]["provider_id"], offer["status"]) for offer in data["offers"]] == [
        ("2", "evaluated"), ("1", "skipped"),
    ]


def test_title_relevance_prioritizes_requested_role_within_eligible_jobs(client, monkeypatch):
    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [
            source_row(1, "Python required. Hardware role.") | {"jobTitle": "Hardware Engineer"},
            source_row(2, "Python required. Flutter analyst role.") | {"jobTitle": "Flutter Analyst"},
            source_row(3, "Python required. Requested Flutter role.") | {"jobTitle": "Senior Flutter Developer"},
        ]})

    def model(request):
        body = json.loads(request.content)
        if "tools" in body:
            return job_search_completion(PREFERENCES | {"keywords": ["flutter"]})
        assert "Requested Flutter role." in request.content.decode()
        return completion(content=json.dumps(output()))

    install_transport(monkeypatch, model, source)
    response = post(client, query="Flutter Developer jobs in Spain", max_offers=1)
    assert response.status_code == 200
    data = response.json()
    assert data["metadata"]["model_calls"] == 2
    assert [(offer["job"]["provider_id"], offer["status"]) for offer in data["offers"]] == [
        ("3", "evaluated"), ("1", "skipped"), ("2", "skipped"),
    ]


def synthetic_job(job_id):
    return Job(
        provider="jobicy", provider_id=job_id, title=f"Synthetic {job_id}",
        attribution="Jobicy", attribution_url="https://jobicy.com/",
        source_url=f"https://jobicy.com/jobs/synthetic-{job_id}",
        description="Python required.", description_quality="full",
    )


def test_ranking_prioritizes_no_mandatory_gaps_then_scores(client, monkeypatch):
    ordered = ["mandatory-gap", "low-coverage", "tie-z", "tie-a", "lower-score"]

    async def find(query, config, sources, service):
        assert query == QUERY
        return SearchResponse(
            preferences=SearchPreferences.model_validate(PREFERENCES),
            jobs=[synthetic_job(job_id).model_copy(update={"description": job_id}) for job_id in ordered],
            providers=[], retrieved=len(ordered), duplicates_removed=0, returned=len(ordered),
            partial_failure=False, next_cursor=None,
        )

    async def analyze(request, config):
        job_id = request.job_description
        gap = job_id == "mandatory-gap"
        row = requirement("not_met" if gap else "met")
        return CompatibilityResponse(
            requirements=[row], strengths=[], recommendations=[], summary="Synthetic result.",
            compatibility_score=100 if gap else 70 if job_id == "lower-score" else 80,
            evidence_coverage_score=40 if job_id == "low-coverage" else 100,
            unmet_required_requirements=[row] if gap else [],
            provider="groq", model=MODEL_CONFIG.model, execution_time_ms=12,
        )

    monkeypatch.setattr(job_hunt, "find_jobs", find)
    monkeypatch.setattr(job_hunt, "analyze", analyze)
    data = post(client, max_offers=5).json()
    assert [offer["job"]["provider_id"] for offer in data["offers"]] == [
        "tie-a", "tie-z", "low-coverage", "lower-score", "mandatory-gap",
    ]
    assert [offer["rank"] for offer in data["offers"]] == [1, 2, 3, 4, 5]


def test_requires_consent_and_sanitizes_invalid_input(client, monkeypatch):
    def configure(consent):
        raise providers.ConsentRequired("Synthetic consent requirement.")

    monkeypatch.setattr(workflows, "load_provider", configure)
    assert post(client, consent_to_share_with=None).status_code == 403
    invalid = post(client, max_offers=6, secret=CV)
    assert invalid.status_code == 422
    assert CV not in invalid.text


def test_optional_concurrency_is_bounded(client, monkeypatch):
    monkeypatch.setattr(workflows, "environment_settings", lambda: {"JOB_HUNT_CONCURRENCY": "2"})
    active = maximum = 0

    def source(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"count": 0, "results": []})
        return httpx.Response(200, json={"jobs": [source_row(i) for i in range(5)]})

    async def model(request):
        nonlocal active, maximum
        if "tools" in json.loads(request.content):
            return job_search_completion()
        active += 1
        maximum = max(maximum, active)
        try:
            await asyncio.sleep(0.01)
            return completion(content=json.dumps(output()))
        finally:
            active -= 1

    install_transport(monkeypatch, model, source)
    response = post(client, max_offers=5)
    assert response.status_code == 200
    assert maximum == 2
    assert response.json()["metadata"]["evaluated"] == 5
    assert response.json()["metadata"]["model_calls"] == 6
