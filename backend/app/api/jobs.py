from agents.exceptions import AgentsException
from fastapi import APIRouter, HTTPException, Response
from openai import APITimeoutError, OpenAIError, RateLimitError

from ..compatibility.providers import ConfigurationError, ConsentRequired, load_provider
from ..jobs.agent import SearchToolNotUsed, find_jobs
from ..jobs.config import load_sources
from ..jobs.schemas import SearchRequest, SearchResponse
from ..jobs.service import CursorExpired, shared_search_service

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])
service = shared_search_service


@router.post("/search")
async def search(request: SearchRequest, response: Response) -> SearchResponse:
    sources = load_sources()
    if sources.adzuna is None and sources.jobicy is None:
        raise HTTPException(503, "Configure at least one job provider before searching.")
    try:
        if request.cursor is not None:
            result = await service.search(sources, service.resume(request.cursor))
        else:
            config = load_provider(request.consent_to_share_with)
            result = await find_jobs(request.query or "", config, sources, service)
    except CursorExpired:
        raise HTTPException(400, "The search cursor is invalid or expired.") from None
    except ConsentRequired:
        raise HTTPException(403, "Explicit consent to use the hosted search model is required.") from None
    except ConfigurationError as error:
        raise HTTPException(503, str(error)) from None
    except RateLimitError:
        raise HTTPException(429, "The search model rate limit was reached.") from None
    except (APITimeoutError, TimeoutError):
        raise HTTPException(504, "The job search timed out.") from None
    except (SearchToolNotUsed, AgentsException, OpenAIError):
        raise HTTPException(502, "The search model did not complete a valid tool call.") from None
    if result.providers and all(report.status != "ok" for report in result.providers):
        response.status_code = 502
    response.headers["Cache-Control"] = "no-store"
    return result
