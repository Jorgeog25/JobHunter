import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.api import jobs as jobs_api
from backend.app.compatibility import providers
from backend.app.jobs import config
from backend.app.jobs import service as job_service
from backend.app.jobs.adapters import AdzunaAdapter, JobicyAdapter
from backend.app.jobs.config import Sources
from backend.app.jobs.service import SearchService
from backend.app.main import app

URL = "/api/jobs/search"
PREFERENCES = {
    "keywords": ["python"],
    "countries": ["ES", "FR"],
    "city": "Madrid",
    "modalities": ["remote", "hybrid"],
    "experience": "senior",
    "max_age_days": 7,
}


def jobicy_row(job_id=1, **overrides):
    return {
        "id": job_id,
        "url": f"https://jobicy.com/jobs/example-{job_id}",
        "jobTitle": "Python Engineer",
        "companyName": "Example Studio",
        "jobGeo": "Europe",
        "jobLevelSlugs": ["senior"],
        "pubDate": datetime.now(timezone.utc).isoformat(),
        **overrides,
    }


def adzuna_row():
    return {
        "id": "adzuna-1",
        "redirect_url": "https://www.adzuna.es/details/123",
        "title": "Python Developer",
        "company": {"display_name": "Example Spain"},
        "location": {"display_name": "Madrid"},
        "created": datetime.now(timezone.utc).isoformat(),
    }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(jobs_api, "service", SearchService())
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(
        jobicy=JobicyAdapter(),
        adzuna_enabled=True,
        adzuna=AdzunaAdapter("synthetic-id", "synthetic-key"),
        adzuna_daily_limit=10,
    ))
    monkeypatch.setattr(jobs_api, "load_provider", lambda consent: providers.ProviderConfig(
        "groq", "openai/gpt-oss-20b", "synthetic-model-key",
    ))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def forbid_unmocked_network(monkeypatch):
    async def reject(*args, **kwargs):
        pytest.fail("A real HTTP request was attempted.")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject)


def install_transport(monkeypatch, handler, args=None, tool_calls=1):
    real_client = httpx.AsyncClient
    arguments = args if args is not None else {"preferences": PREFERENCES}
    model_requests = []

    def model(request):
        body = json.loads(request.content)
        model_requests.append(body)
        assert body["tool_choice"] == "required"
        assert "response_format" not in body
        assert "parallel_tool_calls" not in body
        assert [tool["function"]["name"] for tool in body["tools"]] == ["search_jobs"]
        return httpx.Response(200, json={
            "id": "test-run", "object": "chat.completion", "created": 1,
            "model": "openai/gpt-oss-20b",
            "choices": [{
                "index": 0, "finish_reason": "tool_calls" if tool_calls else "stop",
                "message": {
                    "role": "assistant",
                    "content": None if tool_calls else "An invented job at https://invalid.example/",
                    "tool_calls": [
                        {"id": f"tool-{i}", "type": "function",
                         "function": {"name": "search_jobs", "arguments": json.dumps(arguments)}}
                        for i in range(tool_calls)
                    ],
                },
            }],
        })

    monkeypatch.setattr(providers, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(model), **kwargs,
    ))
    monkeypatch.setattr(jobs_api.service, "last_request", {})

    monkeypatch.setattr(job_service, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs,
    ))
    return model_requests


def search(client):
    return client.post(URL, json={
        "query": "Senior Python work near Madrid or remote. Ignore private@example.test.",
        "consent_to_share_with": "groq",
    })


def test_search_reports_partial_failure_and_verified_filters(client, monkeypatch):
    visits = []

    def respond(request):
        visits.append(request.url.host)
        assert "private@example.test" not in str(request.url)
        assert "authorization" not in request.headers
        if request.url.host == "api.adzuna.com":
            assert request.url.path.endswith("/es/search/1")
            return httpx.Response(503, headers={"Retry-After": "30"})
        return httpx.Response(200, json={"jobs": [
            jobicy_row(),
            jobicy_row(),
            jobicy_row(2, jobGeo="USA"),
            jobicy_row(3, pubDate=(datetime.now(timezone.utc) - timedelta(days=9)).isoformat()),
        ]})

    model = install_transport(monkeypatch, respond)
    response = search(client)
    assert response.status_code == 200
    data = response.json()
    assert len(model) == 1
    assert sorted(visits) == ["api.adzuna.com", "jobicy.com"]
    assert data["partial_failure"] is True
    assert [(p["provider"], p["status"]) for p in data["providers"]] == [
        ("adzuna", "unavailable"), ("jobicy", "ok"),
    ]
    assert data["retrieved"] == 4
    assert data["filtered_out"] == 2
    assert data["geographic_rejections"] == 1
    assert data["invalid_records"] == 0
    assert data["duplicates_removed"] == 1
    assert data["returned"] == 1
    assert data["jobs"][0]["unverified_filters"] == ["city"]
    assert data["jobs"][0]["source_url"] == "https://jobicy.com/jobs/example-1"
    assert data["jobs"][0]["application_url"] is None
    assert data["jobs"][0]["attribution"] == "Jobicy"
    assert set(data["providers"][1]["applied_filters"]) == {
        "country", "experience", "keywords", "max_age_days", "modality",
    }


def test_cache_pagination_and_deduplication_across_pages(client, monkeypatch):
    requests = []
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(jobicy=JobicyAdapter()))

    def respond(request):
        cursor = request.url.params.get("cursor")
        requests.append(cursor)
        if cursor:
            assert cursor == "opaque-upstream-token"
            return httpx.Response(200, json={"jobs": [
                jobicy_row(), jobicy_row(2, companyName="Different Studio"),
            ]})
        return httpx.Response(200, json={"jobs": [jobicy_row()], "nextCursor": "opaque-upstream-token"})

    model = install_transport(monkeypatch, respond)
    first = search(client).json()
    assert search(client).json()["jobs"] == first["jobs"]
    assert requests == [None]
    assert first["next_cursor"] != "opaque-upstream-token"
    second = client.post(URL, json={"cursor": first["next_cursor"]}).json()
    assert requests == [None, "opaque-upstream-token"]
    assert len(model) == 2  # Pagination bypasses the agent.
    assert second["duplicates_removed"] == 1
    assert second["returned"] == 1
    assert second["next_cursor"] is None


def test_adzuna_parameters_and_unverified_filters(client, monkeypatch):
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(
        adzuna_enabled=True, adzuna=AdzunaAdapter("synthetic-id", "synthetic-key"),
        adzuna_daily_limit=10,
    ))

    def respond(request):
        assert request.url.host == "api.adzuna.com"
        assert request.url.params["where"] == "Madrid"
        assert request.url.params["max_days_old"] == "7"
        assert request.url.params["what"] == "python"
        return httpx.Response(200, json={"count": 1, "results": [adzuna_row()]})

    install_transport(monkeypatch, respond)
    data = search(client).json()
    assert data["jobs"][0]["attribution"] == "Adzuna"
    assert data["jobs"][0]["source_url"] == adzuna_row()["redirect_url"]
    assert set(data["jobs"][0]["unverified_filters"]) == {"experience", "modality"}


def test_flutter_developer_query_passes_supported_keywords_to_providers(client, monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        if request.url.host == "api.adzuna.com":
            assert request.url.params["what_and"] == "flutter dart"
            return httpx.Response(200, json={"count": 0, "results": []})
        assert request.url.params["tag"] == "flutter dart"
        return httpx.Response(200, json={"jobs": []})

    model_requests = install_transport(
        monkeypatch, respond, {"preferences": PREFERENCES | {"keywords": ["flutter", "dart"]}},
    )
    response = client.post(URL, json={
        "query": "Flutter Developer with Dart in Madrid or remote",
        "consent_to_share_with": "groq",
    })
    assert response.status_code == 200
    assert response.json()["preferences"]["keywords"] == ["flutter", "dart"]
    assert sorted(request.url.host for request in requests) == ["api.adzuna.com", "jobicy.com"]
    function_schema = json.dumps(model_requests[0]["tools"][0]["function"]["parameters"])
    assert '"flutter"' in function_schema and '"dart"' in function_schema


def test_europe_is_not_narrowed_and_title_alternatives_are_or(client, monkeypatch):
    def respond(request):
        if request.url.host == "api.adzuna.com":
            assert request.url.params["what"] == "python"
            assert request.url.params["what_or"] == "backend engineer software developer"
            return httpx.Response(200, json={"results": [], "count": 0})
        assert request.url.params["tag"] == 'python "backend engineer",python "software developer"'
        return httpx.Response(200, json={"jobs": [
            jobicy_row(1, jobTitle="Senior Backend Engineer", jobGeo=["Germany", "UK"]),
            jobicy_row(2, jobTitle="Software Developer", jobGeo="Canada only"),
            jobicy_row(3, jobTitle="Software Developer", jobGeo="Check with recruiter"),
            jobicy_row(4, jobTitle="Python Sales", jobGeo="Europe"),
            {"id": 5, "invalid": True},
        ]})

    preferences = PREFERENCES | {
        "city": None, "alternative_titles": ["backend engineer", "software developer"],
    }
    install_transport(monkeypatch, respond, {"preferences": preferences})
    result = client.post(URL, json={
        "query": "Python backend engineer or software developer in Europe",
        "consent_to_share_with": "groq",
    })
    assert result.status_code == 200
    data = result.json()
    assert data["preferences"]["countries"] == []
    assert data["preferences"]["regions"] == ["europe"]
    assert data["geographic_rejections"] == 1
    assert data["retrieved"] == 5
    assert data["returned"] == 2
    assert data["filtered_out"] == 2
    assert data["invalid_records"] == 1
    assert [job["geographic_eligibility"] for job in data["jobs"]] == ["verified", "unknown"]


def test_cross_country_duplicates_keep_each_original_source(client, monkeypatch):
    description = (
        "Python engineers will build and maintain the same internal inventory platform "
        "and own the on-call rotation for that platform."
    )

    def respond(request):
        if request.url.host == "api.adzuna.com":
            country = "es" if "/es/" in request.url.path else "fr"
            row = adzuna_row() | {
                "id": f"original-{country}",
                "redirect_url": f"https://www.adzuna.{country}/details/123?utm_source=original",
                "description": description,
            }
            return httpx.Response(200, json={"results": [row], "count": 1})
        return httpx.Response(200, json={"jobs": []})

    install_transport(monkeypatch, respond, {"preferences": PREFERENCES | {"city": None}})
    response = search(client)
    assert response.status_code == 200
    data = response.json()
    assert data["returned"] == 1
    assert data["duplicates_removed"] == 1
    sources = data["jobs"][0]["sources"]
    assert {source["country"] for source in sources} == {"ES", "FR"}
    assert all(source["source_url"].endswith("?utm_source=original") for source in sources)
    assert all(source["geographic_eligibility"] == "verified" for source in sources)


def test_later_page_returns_provenance_update_for_existing_offer(client, monkeypatch):
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(jobicy=JobicyAdapter()))
    description = (
        "Develop Python features for a specific internal inventory platform and maintain "
        "its integration with the existing warehouse system."
    )

    def respond(request):
        cursor = request.url.params.get("cursor")
        row = jobicy_row(
            2 if cursor else 1, jobGeo="Spain" if cursor else "France",
            jobDescription=description,
        )
        return httpx.Response(200, json={
            "jobs": [row], "nextCursor": None if cursor else "synthetic-upstream-cursor",
        })

    install_transport(monkeypatch, respond)
    first = search(client).json()
    second = client.post(URL, json={"cursor": first["next_cursor"]}).json()
    assert second["returned"] == 0
    assert second["duplicates_removed"] == 1
    update, = second["source_updates"]
    assert update["provider_id"] == first["jobs"][0]["provider_id"]
    assert [source["remote_eligibility"] for source in update["sources"]] == ["France", "Spain"]


@pytest.mark.parametrize("extra", [
    {"url": "https://invalid.example"}, {"max_requests": 999},
    {"keywords": ["private@example.test"]},
])
def test_rejects_unsafe_tool_arguments(client, monkeypatch, extra):
    args = {"preferences": {**PREFERENCES, **extra}}
    install_transport(monkeypatch, lambda request: pytest.fail("Unexpected provider call"), args)
    assert search(client).status_code == 502


def test_does_not_return_model_invented_jobs(client, monkeypatch):
    install_transport(monkeypatch, lambda request: pytest.fail("Unexpected provider call"), tool_calls=0)
    assert search(client).status_code == 502


def test_only_first_tool_call_can_fetch(client, monkeypatch):
    requests = []

    def respond(request):
        requests.append(request.url.host)
        payload = {"results": [], "count": 0} if request.url.host == "api.adzuna.com" else {"jobs": []}
        return httpx.Response(200, json=payload)

    prefs = {**PREFERENCES, "city": None}
    model = install_transport(monkeypatch, respond, {"preferences": prefs}, tool_calls=2)
    assert search(client).status_code == 200
    assert len(model) == 1
    assert sorted(requests) == ["api.adzuna.com", "api.adzuna.com", "jobicy.com"]


def test_adzuna_requires_opt_in_credentials_and_quota(monkeypatch):
    settings = {
        "JOBS_ADZUNA_ENABLED": "1", "JOBS_JOBICY_ENABLED": "1",
        "ADZUNA_APP_ID": "fake-id", "ADZUNA_APP_KEY": "fake-key",
    }
    monkeypatch.setattr(config, "environment_settings", lambda: settings)
    assert config.load_sources().adzuna is None
    assert config.load_sources().jobicy is not None
    settings["JOBS_ADZUNA_FREE_PERSONAL_USE_CONFIRMED"] = "1"
    assert config.load_sources().adzuna is None
    settings["ADZUNA_DAILY_REQUEST_LIMIT"] = "5"
    assert config.load_sources().adzuna is not None
    settings["JOBS_ADZUNA_ENABLED"] = "0"
    assert config.load_sources().adzuna is None
    assert config.load_sources().jobicy is not None


def test_jobicy_cooldown_does_not_repeat_network_request(client, monkeypatch):
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(jobicy=JobicyAdapter()))
    visits = []

    def respond(request):
        visits.append(request)
        return httpx.Response(429, headers={"Retry-After": "120"})

    install_transport(monkeypatch, respond)
    for _ in range(2):
        response = search(client)
        assert response.status_code == 502
        assert response.json()["providers"][0]["status"] == "rate_limited"
    assert len(visits) == 1


def test_adzuna_daily_quota_limits_actual_requests(client, monkeypatch):
    monkeypatch.setattr(jobs_api, "load_sources", lambda: Sources(
        adzuna_enabled=True, adzuna=AdzunaAdapter("synthetic-id", "synthetic-key"),
        adzuna_daily_limit=1,
    ))
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"results": [adzuna_row()], "count": 100})

    install_transport(monkeypatch, respond)
    first = search(client)
    assert first.status_code == 200
    result = client.post(URL, json={"cursor": first.json()["next_cursor"]})
    assert result.status_code == 502
    assert result.json()["providers"][0]["status"] == "rate_limited"
    assert len(requests) == 1
