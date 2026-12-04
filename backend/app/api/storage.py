import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from ..storage.database import Database
from ..storage.repository import Conflict, NotFound, Repository
from ..storage.schemas import (
    ApplicationCreate, ApplicationDetail, ApplicationRecord, ApplicationStatus, ApplicationUpdate,
    Page, RunDetail, RunRecord, SaveJob, SaveRun, SavedJob, SavedJobDetail,
)


class StorageRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request) -> Response:
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Invalid local storage request.") from None
            except NotFound:
                raise HTTPException(404, "Saved record not found.") from None
            except Conflict as error:
                raise HTTPException(409, str(error)) from None
            except sqlite3.IntegrityError:
                raise HTTPException(409, "The request conflicts with saved records.") from None
            except (OSError, sqlite3.DatabaseError):
                raise HTTPException(503, "The local database is unavailable.") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return handle


router = APIRouter(prefix="/api", route_class=StorageRoute)
local_repository = Repository(Database())


def get_repository() -> Repository:
    return local_repository


Storage = Annotated[Repository, Depends(get_repository)]
RecordId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2**31 - 1)]


@router.get("/jobs", tags=["Saved jobs"], response_model=Page[SavedJob])
def list_jobs(repository: Storage, limit: Limit = 20, offset: Offset = 0):
    """List locally saved jobs, newest ID first."""
    return repository.list_jobs(limit, offset)


@router.post("/jobs", tags=["Saved jobs"], response_model=SavedJob)
def save_job(job: SaveJob, repository: Storage):
    """Save a public job record and merge source records already linked to it."""
    return repository.save_job(job)


@router.get("/jobs/{job_id}", tags=["Saved jobs"], response_model=SavedJobDetail)
def get_job(job_id: RecordId, repository: Storage):
    """Read a saved job, its source records, and assessments from saved runs."""
    return repository.get_job(job_id)


@router.delete("/jobs/{job_id}", tags=["Saved jobs"], status_code=204)
def delete_job(job_id: RecordId, repository: Storage):
    """Delete the job, its sources, application history, assessments, and run memberships."""
    repository.delete_job(job_id)
    return Response(status_code=204)


@router.get("/search-runs", tags=["Saved search runs"], response_model=Page[RunRecord])
def list_runs(repository: Storage, limit: Limit = 20, offset: Offset = 0):
    """List saved workflow runs, newest ID first."""
    return repository.list_runs(limit, offset)


@router.post("/search-runs", tags=["Saved search runs"], response_model=RunDetail, status_code=201)
def save_run(request: SaveRun, repository: Storage):
    """Save a workflow response atomically. CV excerpts require a separate opt-in."""
    return repository.save_run(request)


@router.get("/search-runs/{run_id}", tags=["Saved search runs"], response_model=RunDetail)
def get_run(run_id: RecordId, repository: Storage):
    """Read the recorded run and its surviving offers and assessments."""
    return repository.get_run(run_id)


@router.delete("/search-runs/{run_id}", tags=["Saved search runs"], status_code=204)
def delete_run(run_id: RecordId, repository: Storage):
    """Delete the run, its memberships, assessments, and CV excerpts; keep jobs and applications."""
    repository.delete_run(run_id)
    return Response(status_code=204)


@router.get("/applications", tags=["Applications"], response_model=Page[ApplicationRecord])
def list_applications(
    repository: Storage, limit: Limit = 20, offset: Offset = 0, status: ApplicationStatus | None = None,
):
    """List applications, optionally restricted to one status."""
    return repository.list_applications(limit, offset, status)


@router.post("/applications", tags=["Applications"], response_model=ApplicationDetail, status_code=201)
def create_application(request: ApplicationCreate, repository: Storage):
    """Create the application and its first status history entry."""
    return repository.create_application(request)


@router.get("/applications/{application_id}", tags=["Applications"], response_model=ApplicationDetail)
def get_application(application_id: RecordId, repository: Storage):
    """Read an application with its status history in chronological order."""
    return repository.get_application(application_id)


@router.patch("/applications/{application_id}", tags=["Applications"], response_model=ApplicationDetail)
def update_application(application_id: RecordId, request: ApplicationUpdate, repository: Storage):
    """Update notes or status and append history only when the status changes."""
    return repository.update_application(application_id, request)


@router.delete("/applications/{application_id}", tags=["Applications"], status_code=204)
def delete_application(application_id: RecordId, repository: Storage):
    """Delete the application and its status history; keep the job and search runs."""
    repository.delete_application(application_id)
    return Response(status_code=204)
