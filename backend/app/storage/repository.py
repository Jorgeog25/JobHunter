import json
import sqlite3
from collections.abc import Sequence

from ..compatibility.diagnostics import SAFE_UPSTREAM_CODES
from ..jobs.schemas import JobSource
from .database import Database
from .migrations import NOW
from .schemas import (
    ApplicationCreate, ApplicationStatus, ApplicationUpdate, SaveAssessment, SaveJob, SaveRun, SaveRunOffer,
)

SCORING_ALGORITHM_VERSION = "weighted-evidence-v1"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def encode(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def require_row(row: sqlite3.Row | None) -> sqlite3.Row:
    if row is None:
        raise NotFound
    return row


def pagination(items: list, limit: int, offset: int, total: int) -> dict:
    return {"items": items, "limit": limit, "offset": offset, "total": total}


def assessment_record(row: sqlite3.Row) -> dict:
    record = dict(row)
    for field in ("diagnostics", "cv_evidence"):
        if record[field] is not None:
            record[field] = json.loads(record[field])
    return record


def run_record(row: sqlite3.Row) -> dict:
    record = dict(row)
    for field in ("preferences", "providers", "metrics"):
        record[field] = json.loads(record[field])
    return record


def safe_diagnostics(offer: SaveRunOffer) -> dict | None:
    diagnostics = {}
    if offer.reason is not None:
        diagnostics["reason"] = offer.reason
    if offer.assessment_reason is not None:
        diagnostics["assessment_reason"] = offer.assessment_reason.value
    if offer.provider_error:
        error = offer.provider_error
        diagnostics["provider_kind"] = error.kind
        code = error.upstream_code
        diagnostics["upstream_code"] = code if code in SAFE_UPSTREAM_CODES else "unavailable"
        if error.upstream_status is not None and 100 <= error.upstream_status <= 599:
            diagnostics["upstream_status"] = error.upstream_status
    return diagnostics or None


def evidence_excerpts(assessment: SaveAssessment) -> list[dict]:
    # Keep only limited, individually cited text. Report prose is never persisted.
    excerpts = []
    seen = set()
    for requirement in assessment.requirements:
        if requirement.origin != "explicit" or requirement.status == "unknown":
            continue
        excerpt = requirement.cv_evidence.strip()[:420]
        if excerpt and excerpt not in seen:
            excerpts.append({"requirement": requirement.requirement[:200], "excerpt": excerpt})
            seen.add(excerpt)
        if len(excerpts) == 12:
            break
    return excerpts


class Repository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def _save_job(self, db: sqlite3.Connection, job: SaveJob) -> int:
        primary = JobSource.model_validate(job.model_dump(include=set(JobSource.model_fields)))
        sources = (primary, *job.sources)
        identities: dict[tuple[str, str], sqlite3.Row | None] = {}
        for source in sources:
            identity = (source.provider, source.provider_id)
            if identity not in identities:
                identities[identity] = db.execute(
                    "SELECT id, job_id FROM job_sources WHERE provider = ? AND provider_id = ?",
                    identity,
                ).fetchone()
        matches = {row["job_id"] for row in identities.values() if row is not None}
        if len(matches) > 1:
            raise Conflict("These sources belong to different saved jobs.")
        data = encode(job.model_dump(mode="json", exclude={"sources"}))
        if matches:
            job_id = matches.pop()
            db.execute(f"UPDATE jobs SET data = ?, updated_at = {NOW} WHERE id = ?", (data, job_id))
        else:
            job_id = db.execute("INSERT INTO jobs(data) VALUES (?)", (data,)).lastrowid
        source_ids = {identity: row["id"] for identity, row in identities.items() if row is not None}
        for source in sources:
            identity = (source.provider, source.provider_id)
            source_id = source_ids.get(identity)
            if source_id is None:
                source_id = db.execute(
                    "INSERT INTO job_sources(job_id, provider, provider_id) VALUES (?, ?, ?)",
                    (job_id, *identity),
                ).lastrowid
                source_ids[identity] = source_id
            db.execute(
                "INSERT INTO job_source_records(source_id, data) VALUES (?, ?) ON CONFLICT DO NOTHING",
                (source_id, encode(source.model_dump(mode="json"))),
            )
        return job_id

    def _job_record(self, db: sqlite3.Connection, row: sqlite3.Row) -> dict:
        record = dict(row)
        job = json.loads(record.pop("data"))
        rows = db.execute(
            """SELECT r.data FROM job_source_records AS r
               JOIN job_sources AS s ON s.id = r.source_id
               WHERE s.job_id = ? ORDER BY s.id, r.rowid""",
            (row["id"],),
        )
        job["sources"] = [json.loads(source["data"]) for source in rows]
        return record | {"job": job}

    def save_job(self, job: SaveJob) -> dict:
        with self.database.transaction(write=True) as db:
            job_id = self._save_job(db, job)
            return self._job_record(db, require_row(db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()))

    def list_jobs(self, limit: int, offset: int) -> dict:
        with self.database.transaction() as db:
            total = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            rows = db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))
            return pagination([self._job_record(db, row) for row in rows], limit, offset, total)

    def get_job(self, job_id: int) -> dict:
        with self.database.transaction() as db:
            job = self._job_record(db, require_row(db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()))
            rows = db.execute("SELECT * FROM assessments WHERE job_id = ? ORDER BY run_id DESC", (job_id,))
            return job | {"assessments": [assessment_record(row) for row in rows]}

    def delete_job(self, job_id: int) -> None:
        with self.database.transaction(write=True) as db:
            if not db.execute("DELETE FROM jobs WHERE id = ?", (job_id,)).rowcount:
                raise NotFound

    def _save_assessment(
        self, db: sqlite3.Connection, run_id: int, job_id: int,
        offer: SaveRunOffer, include_cv_evidence: bool,
    ) -> None:
        assessment = offer.compatibility
        diagnostics = safe_diagnostics(offer)
        db.execute(
            """INSERT INTO assessments(
                   run_id, job_id, status, compatibility_score, evidence_coverage_score,
                   unmet_required_count, scoring_algorithm_version, diagnostics, cv_evidence
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id, job_id, offer.status,
                assessment.compatibility_score if assessment else None,
                assessment.evidence_coverage_score if assessment else None,
                len(assessment.unmet_required_requirements) if assessment else None,
                SCORING_ALGORITHM_VERSION,
                encode(diagnostics) if diagnostics is not None else None,
                encode(evidence_excerpts(assessment)) if assessment and include_cv_evidence else None,
            ),
        )

    def save_run(self, request: SaveRun) -> dict:
        result = request.result
        with self.database.transaction(write=True) as db:
            # The public workflow response may contain prose, model names, and CV excerpts.
            # Store a specific projection instead of serializing that response wholesale.
            metrics = result.metadata.model_dump(mode="json", exclude={"model"}) | {
                name: getattr(result, name) for name in (
                    "retrieved", "returned", "duplicates_removed", "filtered_out",
                    "invalid_records", "geographic_rejections",
                )
            }
            run_id = db.execute(
                "INSERT INTO search_runs(preferences, providers, metrics, includes_cv_evidence) VALUES (?, ?, ?, ?)",
                (
                    result.preferences.model_dump_json(),
                    encode([provider.model_dump(mode="json") for provider in result.providers]),
                    encode(metrics),
                    int(request.include_cv_evidence),
                ),
            ).lastrowid
            seen = set()
            for position, offer in enumerate(result.offers, start=1):
                job_id = self._save_job(db, offer.job)
                if job_id in seen:
                    raise Conflict("The search run repeats the same saved job.")
                seen.add(job_id)
                dates = require_row(db.execute(
                    "SELECT created_at, updated_at FROM jobs WHERE id = ?", (job_id,),
                ).fetchone())
                snapshot = {"id": job_id, "job": offer.job.model_dump(mode="json"), **dict(dates)}
                db.execute(
                    """INSERT INTO search_run_jobs(
                           run_id, job_id, position, job_snapshot, status, rank, description_quality, reason
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        run_id, job_id, position, encode(snapshot), offer.status, offer.rank,
                        offer.description_quality, offer.reason,
                    ),
                )
                if offer.status in {"evaluated", "failed"}:
                    self._save_assessment(db, run_id, job_id, offer, request.include_cv_evidence)
            return self._run_detail(db, run_id)

    def list_runs(self, limit: int, offset: int) -> dict:
        with self.database.transaction() as db:
            total = db.execute("SELECT COUNT(*) FROM search_runs").fetchone()[0]
            rows = db.execute("SELECT * FROM search_runs ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))
            return pagination([run_record(row) for row in rows], limit, offset, total)

    def _run_detail(self, db: sqlite3.Connection, run_id: int) -> dict:
        run = run_record(require_row(db.execute("SELECT * FROM search_runs WHERE id = ?", (run_id,)).fetchone()))
        assessments = {
            row["job_id"]: assessment_record(row)
            for row in db.execute("SELECT * FROM assessments WHERE run_id = ?", (run_id,))
        }
        rows = db.execute(
            """SELECT job_id, job_snapshot, position, status, rank, description_quality, reason
               FROM search_run_jobs WHERE run_id = ? ORDER BY position""",
            (run_id,),
        )
        offers = []
        for row in rows:
            offer = {name: row[name] for name in ("position", "status", "rank", "description_quality", "reason")}
            offers.append(offer | {
                "job": json.loads(row["job_snapshot"]), "assessment": assessments.get(row["job_id"]),
            })
        return run | {"offers": offers}

    def get_run(self, run_id: int) -> dict:
        with self.database.transaction() as db:
            return self._run_detail(db, run_id)

    def delete_run(self, run_id: int) -> None:
        with self.database.transaction(write=True) as db:
            if not db.execute("DELETE FROM search_runs WHERE id = ?", (run_id,)).rowcount:
                raise NotFound

    def _application_detail(self, db: sqlite3.Connection, application_id: int) -> dict:
        record = require_row(db.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone())
        history = db.execute(
            "SELECT status, changed_at FROM application_status_history WHERE application_id = ? ORDER BY id",
            (application_id,),
        )
        return dict(record) | {"status_history": [dict(change) for change in history]}

    def create_application(self, request: ApplicationCreate) -> dict:
        with self.database.transaction(write=True) as db:
            require_row(db.execute("SELECT id FROM jobs WHERE id = ?", (request.job_id,)).fetchone())
            if db.execute("SELECT id FROM applications WHERE job_id = ?", (request.job_id,)).fetchone():
                raise Conflict("This job already has an application.")
            application_id = db.execute(
                "INSERT INTO applications(job_id, status, notes) VALUES (?, ?, ?)",
                (request.job_id, request.status, request.notes),
            ).lastrowid
            db.execute(
                "INSERT INTO application_status_history(application_id, status) VALUES (?, ?)",
                (application_id, request.status),
            )
            return self._application_detail(db, application_id)

    def list_applications(self, limit: int, offset: int, status: ApplicationStatus | None) -> dict:
        with self.database.transaction() as db:
            where = " WHERE status = ?" if status else ""
            params: Sequence[str | int] = (status,) if status else ()
            total = db.execute("SELECT COUNT(*) FROM applications" + where, params).fetchone()[0]
            rows = db.execute(
                "SELECT * FROM applications" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
            return pagination([dict(row) for row in rows], limit, offset, total)

    def get_application(self, application_id: int) -> dict:
        with self.database.transaction() as db:
            return self._application_detail(db, application_id)

    def update_application(self, application_id: int, request: ApplicationUpdate) -> dict:
        with self.database.transaction(write=True) as db:
            application = require_row(db.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone())
            status = request.status or application["status"]
            notes = request.notes if request.notes is not None else application["notes"]
            if status != application["status"] or notes != application["notes"]:
                db.execute(
                    f"UPDATE applications SET status = ?, notes = ?, updated_at = {NOW} WHERE id = ?",
                    (status, notes, application_id),
                )
                if status != application["status"]:
                    db.execute(
                        "INSERT INTO application_status_history(application_id, status) VALUES (?, ?)",
                        (application_id, status),
                    )
            return self._application_detail(db, application_id)

    def delete_application(self, application_id: int) -> None:
        with self.database.transaction(write=True) as db:
            if not db.execute("DELETE FROM applications WHERE id = ?", (application_id,)).rowcount:
                raise NotFound
