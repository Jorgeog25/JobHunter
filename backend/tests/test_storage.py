import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.api.storage import get_repository
from backend.app.main import app
from backend.app.storage.database import Database
from backend.app.storage.repository import SCORING_ALGORITHM_VERSION, Repository


@pytest.fixture
def store(tmp_path, monkeypatch):
    async def reject_network(*args, **kwargs):
        pytest.fail("A storage operation attempted a network request.")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject_network)
    database = Database(tmp_path / "local_data" / "test.sqlite3")
    repository = Repository(database)
    monkeypatch.setitem(app.dependency_overrides, get_repository, lambda: repository)
    with TestClient(app) as client:
        yield client, database


def source(provider="jobicy", provider_id="test-1", country="ES"):
    host = "jobicy.com" if provider == "jobicy" else "adzuna.es"
    return {
        "provider": provider,
        "provider_id": provider_id,
        "country": country,
        "attribution": provider,
        "attribution_url": f"https://{host}/",
        "source_url": f"https://{host}/jobs/{provider_id}",
    }


def job(provider_id="test-1", **changes):
    return source(provider_id=provider_id) | {"title": "Synthetic Python engineer", **changes}


def analysis():
    return {
        "requirements": [{
            "requirement": "Private criterion label",
            "category": "technical_skills",
            "priority": "required",
            "status": "met",
            "job_evidence": "Python required.",
            "cv_evidence": "Synthetic private CV excerpt",
        }],
        "strengths": ["Private strength"],
        "recommendations": ["Private recommendation"],
        "summary": "Private summary",
        "compatibility_score": 87,
        "evidence_coverage_score": 92,
        "unmet_required_requirements": [],
        "provider": "groq",
        "model": "Private model value",
        "execution_time_ms": 5,
    }


def offer(record, status="evaluated"):
    if status == "evaluated":
        return {
            "job": record, "status": status, "description_quality": "full",
            "compatibility": analysis(), "rank": 1,
        }
    return {
        "job": record, "status": status, "description_quality": "partial",
        "reason": "model_error",
        "provider_error": {
            "kind": "structured_output_rejected", "exception_type": "Private exception text",
            "upstream_status": 400, "upstream_code": "Private upstream payload",
        },
    }


def run_payload(*offers, consent=True, evidence=False):
    return {
        "persist": consent,
        "include_cv_evidence": evidence,
        "result": {
            "preferences": {
                "keywords": ["python"], "countries": ["ES"], "city": None,
                "modalities": [], "experience": None, "max_age_days": None,
            },
            "offers": list(offers),
            "providers": [],
            "retrieved": len(offers),
            "returned": len(offers),
            "duplicates_removed": 0,
            "metadata": {
                "provider": "groq", "model": "Private model value", "max_offers": 3,
                "concurrency": 1, "model_calls": 3, "model_call_limit": 4,
                "remaining_model_calls": 1, "job_provider_request_limit": 3, "elapsed_ms": 30,
                "evaluated": sum(item["status"] == "evaluated" for item in offers),
                "failed": sum(item["status"] == "failed" for item in offers),
                "skipped": 0, "insufficient_description": 0,
                "partial_failure": any(item["status"] == "failed" for item in offers),
            },
        },
    }


def test_versioned_database_initializes_lazily_and_reopens(store):
    client, database = store
    assert not database.path.exists()
    assert client.get("/health").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths["/api/search-runs"]) == {"get", "post"}
    assert set(paths["/api/search-runs/{run_id}"]) == {"get", "delete"}
    assert not database.path.exists()
    response = client.post("/api/jobs", json=job())
    assert response.status_code == 200
    reopened = Repository(Database(database.path))
    assert reopened.get_job(response.json()["id"])["job"]["title"] == "Synthetic Python engineer"
    with database.transaction() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_jobs_merge_sources_by_identity_and_preserve_distinct_variants(store):
    client, database = store
    alias = source("adzuna", "synthetic-2")
    first = client.post("/api/jobs", json=job(sources=[alias])).json()
    variant = alias | {"country": "FR", "source_url": "https://adzuna.fr/jobs/synthetic-2"}
    updated = client.post("/api/jobs", json=variant | {"title": "Updated role"}).json()
    assert updated["id"] == first["id"]
    assert {row["source_url"] for row in updated["job"]["sources"]} == {
        first["job"]["source_url"], alias["source_url"], variant["source_url"],
    }
    assert client.get("/api/jobs?limit=1").json()["total"] == 1
    with database.transaction() as connection:
        assert connection.execute("SELECT COUNT(*) FROM job_sources").fetchone()[0] == 2
        assert connection.execute("SELECT COUNT(*) FROM job_source_records").fetchone()[0] == 3


def test_sources_cannot_link_two_independent_jobs(store):
    client, _ = store
    client.post("/api/jobs", json=job("one"))
    client.post("/api/jobs", json=job("two"))
    assert client.post("/api/jobs", json=job("one", sources=[source(provider_id="two")])).status_code == 409
    assert client.get("/api/jobs").json()["total"] == 2


def test_runs_save_safe_metrics_and_null_failed_scores_without_consent_for_evidence(store):
    client, database = store
    payload = run_payload(offer(job()), offer(job("test-failed"), "failed"))
    result = client.post("/api/search-runs", json=payload)
    assert result.status_code == 201
    record = result.json()
    assert record["metrics"]["returned"] == 2
    successful, failed = [item["assessment"] for item in record["offers"]]
    assert successful["compatibility_score"] == 87
    assert successful["evidence_coverage_score"] == 92
    assert successful["scoring_algorithm_version"] == SCORING_ALGORITHM_VERSION
    assert successful["cv_evidence"] is None
    assert failed["compatibility_score"] is None
    assert failed["evidence_coverage_score"] is None
    assert failed["scoring_algorithm_version"] == SCORING_ALGORITHM_VERSION
    assert failed["diagnostics"]["upstream_status"] == 400
    assert failed["diagnostics"]["upstream_code"] == "unavailable"
    assert "private" not in result.text.casefold()
    assert b"private" not in database.path.read_bytes().lower()
    second = client.post("/api/search-runs", json=payload).json()
    page = client.get("/api/search-runs?limit=1&offset=1").json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [record["id"]]
    assert second["id"] != record["id"]
    assert len(client.get(f"/api/jobs/{record['offers'][0]['job']['id']}").json()["assessments"]) == 2
    client.post("/api/jobs", json=job(title="Current title"))
    assert client.get(f"/api/search-runs/{record['id']}").json()["offers"][0]["job"]["job"]["title"] == (
        "Synthetic Python engineer"
    )


def test_evidence_is_separately_opt_in_and_raw_fields_are_rejected(store):
    client, database = store
    assert client.post("/api/search-runs", json=run_payload(offer(job()), consent=False)).status_code == 422
    assert not database.path.exists()
    for field in ("cv_text", "api_key", "raw_model_response"):
        invalid = run_payload(offer(job()))
        invalid["result"][field] = "Private raw secret"
        response = client.post("/api/search-runs", json=invalid)
        assert response.status_code == 422
        assert "Private raw secret" not in response.text
    saved = client.post("/api/search-runs", json=run_payload(offer(job()), evidence=True))
    assert saved.status_code == 201
    assert saved.json()["offers"][0]["assessment"]["cv_evidence"] == [{
        "requirement": "Private criterion label", "excerpt": "Synthetic private CV excerpt",
    }]
    db_bytes = database.path.read_bytes()
    assert b"Synthetic private CV excerpt" in db_bytes
    for marker in (b"Private summary", b"Private recommendation", b"Private strength", b"Private raw secret"):
        assert marker not in db_bytes


def test_run_rolls_back_after_database_failure_on_later_offer(store):
    client, database = store
    existing = client.post("/api/jobs", json=job()).json()
    with database.transaction(write=True) as db:
        db.execute("""CREATE TRIGGER synthetic_failure BEFORE INSERT ON assessments
                      WHEN NEW.status = 'failed' BEGIN SELECT RAISE(ABORT, 'synthetic'); END""")
    payload = run_payload(
        offer(job(title="This update must roll back", sources=[source("adzuna", "to-remove")])),
        offer(job("unsaved"), "failed"),
    )
    assert client.post("/api/search-runs", json=payload).status_code == 409
    assert client.get("/api/search-runs").json()["total"] == 0
    assert client.get("/api/jobs").json()["items"] == [existing]
    with database.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM assessments").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM search_run_jobs").fetchone()[0] == 0


def test_application_status_changes_and_notes_are_independent(store):
    client, _ = store
    job_id = client.post("/api/jobs", json=job()).json()["id"]
    notes = "Interview prep; review the team's Python stack."
    created = client.post("/api/applications", json={"job_id": job_id, "notes": notes})
    assert created.status_code == 201
    path = f"/api/applications/{created.json()['id']}"
    assert client.post("/api/applications", json={"job_id": job_id}).status_code == 409
    for status in ("applied", "interview", "offer", "rejected", "withdrawn"):
        assert client.patch(path, json={"status": status}).status_code == 200
    changed = client.patch(path, json={"notes": notes, "status": "withdrawn"}).json()
    assert changed["notes"] == notes
    assert [entry["status"] for entry in changed["status_history"]] == [
        "saved", "applied", "interview", "offer", "rejected", "withdrawn",
    ]
    assert all(entry["changed_at"].endswith("Z") for entry in changed["status_history"])
    assert "created_at" in changed and "updated_at" in changed
    assert client.get("/api/applications?status=withdrawn").json()["total"] == 1
    assert client.get("/api/applications?status=interview").json()["total"] == 0
    assert client.patch(path, json={"status": "invalid"}).status_code == 422
    assert client.patch(path, json={"notes": ""}).json()["notes"] == ""


def test_deletion_cascades_are_local_to_each_record(store):
    client, database = store
    payload = run_payload(offer(job()))
    first = client.post("/api/search-runs", json=payload).json()
    second = client.post("/api/search-runs", json=payload).json()
    job_id = first["offers"][0]["job"]["id"]
    application_id = client.post("/api/applications", json={"job_id": job_id}).json()["id"]
    assert client.delete(f"/api/search-runs/{first['id']}").status_code == 204
    assert client.get(f"/api/search-runs/{first['id']}").status_code == 404
    assert len(client.get(f"/api/jobs/{job_id}").json()["assessments"]) == 1
    assert client.get(f"/api/applications/{application_id}").status_code == 200
    assert client.delete(f"/api/applications/{application_id}").status_code == 204
    assert client.get(f"/api/jobs/{job_id}").status_code == 200
    client.post("/api/applications", json={"job_id": job_id})
    assert client.delete(f"/api/jobs/{job_id}").status_code == 204
    assert client.get(f"/api/jobs/{job_id}").status_code == 404
    preserved = client.get(f"/api/search-runs/{second['id']}").json()
    assert preserved["offers"] == []
    assert preserved["metrics"]["returned"] == 1
    with database.transaction() as db:
        for table in ("job_sources", "job_source_records", "assessments", "applications", "application_status_history"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
