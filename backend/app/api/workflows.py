from fastapi import APIRouter, HTTPException, Response

from ..compatibility.providers import ConfigurationError, ConsentRequired, environment_settings, load_provider
from ..jobs.config import load_sources
from ..jobs.service import shared_search_service
from ..workflows.job_hunt import JobHuntSearchError, run_job_hunt
from ..workflows.schemas import JobHuntRequest, JobHuntResponse

router = APIRouter(prefix="/api/workflows", tags=["Workflows"])


@router.post("/job-hunt")
async def job_hunt(request: JobHuntRequest, response: Response) -> JobHuntResponse:
    sources = load_sources()
    if sources.adzuna is None and sources.jobicy is None:
        raise HTTPException(503, "Configure at least one job provider before searching.")
    try:
        config = load_provider(request.consent_to_share_with)
    except ConsentRequired:
        raise HTTPException(403, "Explicit consent to use the hosted workflow model is required.") from None
    except ConfigurationError as error:
        raise HTTPException(503, str(error)) from None

    concurrency = 2 if environment_settings().get("JOB_HUNT_CONCURRENCY") == "2" else 1
    try:
        result = await run_job_hunt(request, config, sources, shared_search_service, concurrency)
    except JobHuntSearchError as error:
        raise HTTPException(error.status_code, error.detail) from None
    if result.providers and all(report.status != "ok" for report in result.providers):
        response.status_code = 502
    response.headers["Cache-Control"] = "no-store"
    return result
