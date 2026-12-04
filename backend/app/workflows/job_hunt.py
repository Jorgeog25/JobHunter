import asyncio

from agents.exceptions import AgentsException
from openai import APITimeoutError, OpenAIError, RateLimitError

from ..compatibility.agent import analyze
from ..compatibility.diagnostics import provider_diagnostic
from ..compatibility.providers import ProviderConfig
from ..compatibility.schemas import CompatibilityRequest
from ..compatibility.scoring import InvalidAssessment
from ..jobs.agent import SearchToolNotUsed, find_jobs
from ..jobs.config import Sources
from ..jobs.filtering import requested_titles, title_relevance
from ..jobs.schemas import Job
from ..jobs.service import MAX_PROVIDER_REQUESTS, SearchService
from .budget import ModelBudget, ModelCallBlocked, ModelRateGate
from .schemas import JobHuntMetadata, JobHuntOffer, JobHuntRequest, JobHuntResponse, StopReason

WORKFLOW_TIMEOUT_SECONDS = 120
model_gate = ModelRateGate()


class JobHuntSearchError(Exception):
    def __init__(self, status_code: int, detail: str, budget: ModelBudget) -> None:
        self.status_code = status_code
        self.detail = {
            "message": detail,
            "model_calls": budget.used,
            "model_call_limit": budget.limit,
            "remaining_model_calls": budget.limit - budget.used,
        }
        super().__init__(detail)


def new_offer(job: Job) -> JobHuntOffer:
    has_description = bool(job.description)
    return JobHuntOffer(
        job=job,
        status="skipped" if has_description else "insufficient_description",
        description_quality=job.description_quality,
        warnings=["partial_description"] if job.description_quality == "partial" else [],
        reason="offer_limit" if has_description else "description_missing",
    )


async def evaluate(
    offer: JobHuntOffer, request: JobHuntRequest, config: ProviderConfig, budget: ModelBudget,
) -> None:
    reason = budget.reason()
    if reason is not None:
        offer.reason = reason
        return
    with budget.track_call() as call:
        try:
            async with asyncio.timeout_at(budget.deadline):
                assessment = await analyze(CompatibilityRequest(
                    cv_text=request.cv_text, job_description=offer.job.description or "",
                    consent_to_share_with=request.consent_to_share_with,
                ), config)
        except RateLimitError as error:
            if budget.stopped != "model_rate_limited":
                budget.stop_for_rate_limit(error.response.headers.get("Retry-After", ""))
            offer.status, offer.reason = "failed", "model_rate_limited"
            offer.provider_error = provider_diagnostic(error)
        except (APITimeoutError, TimeoutError) as error:
            if asyncio.get_running_loop().time() >= budget.deadline:
                budget.stopped = budget.stopped or "deadline_exceeded"
                offer.status = "failed" if call.sent else "skipped"
                offer.reason = "deadline_exceeded"
            else:
                offer.status, offer.reason = "failed", "model_timeout"
                offer.provider_error = provider_diagnostic(error)
        except (ModelCallBlocked, OpenAIError, AgentsException) as error:
            if call.blocked is not None:
                offer.status = "failed" if call.sent else "skipped"
                offer.reason = call.blocked
            else:
                offer.status, offer.reason = "failed", "model_error"
                offer.provider_error = provider_diagnostic(error)
        except InvalidAssessment as error:
            offer.status, offer.reason = "failed", "invalid_assessment"
            offer.assessment_reason = error.reason
        else:
            if not any(item.origin == "explicit" for item in assessment.requirements):
                offer.status, offer.reason = "insufficient_description", "no_assessable_requirements"
            else:
                offer.status, offer.reason, offer.compatibility = "evaluated", None, assessment


def rank_offers(offers: list[JobHuntOffer]) -> list[JobHuntOffer]:
    ranked = []
    unranked = []
    for offer in offers:
        analysis = offer.compatibility
        if analysis is None:
            unranked.append(offer)
            continue
        unmet = len(analysis.unmet_required_requirements)
        key = (
            unmet > 0, -analysis.compatibility_score, -analysis.evidence_coverage_score,
            unmet, offer.job.provider, offer.job.provider_id,
        )
        ranked.append((key, offer))
    ranked.sort(key=lambda result: result[0])
    return [
        offer.model_copy(update={"rank": rank})
        for rank, (_, offer) in enumerate(ranked, start=1)
    ] + unranked


async def run_job_hunt(
    request: JobHuntRequest, config: ProviderConfig, sources: Sources,
    search_service: SearchService, concurrency: int = 1,
) -> JobHuntResponse:
    loop = asyncio.get_running_loop()
    start = loop.time()
    budget = ModelBudget(1 + request.max_offers, start + WORKFLOW_TIMEOUT_SECONDS, config.provider, model_gate)
    concurrency = min(2, max(1, concurrency))
    with budget.track_call() as call:
        try:
            async with asyncio.timeout_at(budget.deadline):
                search = await find_jobs(request.query, config, sources, search_service)
        except RateLimitError as error:
            if budget.stopped != "model_rate_limited":
                budget.stop_for_rate_limit(error.response.headers.get("Retry-After", ""))
            raise JobHuntSearchError(429, "The search model rate limit was reached.", budget) from None
        except (APITimeoutError, TimeoutError):
            raise JobHuntSearchError(504, "The job search timed out.", budget) from None
        except (ModelCallBlocked, SearchToolNotUsed, OpenAIError, AgentsException):
            if call.blocked == "model_rate_limited":
                raise JobHuntSearchError(429, "The search model rate limit was reached.", budget) from None
            raise JobHuntSearchError(502, "The job search could not be completed.", budget) from None

    offers = [new_offer(job) for job in search.jobs]
    titles = requested_titles(request.query, search.preferences)
    candidates = sorted(
        (offer for offer in offers if offer.status == "skipped"),
        key=lambda offer: (
            offer.job.geographic_eligibility != "verified",
            *title_relevance(offer.job, titles, search.preferences),
        ),
    )[:request.max_offers]
    stop: StopReason | None = None
    for offset in range(0, len(candidates), concurrency):
        stop = budget.reason()
        if stop is not None:
            for offer in candidates[offset:]:
                offer.reason = stop
            break
        batch = candidates[offset:offset + concurrency]
        await asyncio.gather(*(evaluate(offer, request, config, budget) for offer in batch))
    stop = stop or budget.stopped or next(
        (offer.reason for offer in candidates if offer.status == "skipped"), None,
    )

    counts = {status: sum(offer.status == status for offer in offers) for status in (
        "evaluated", "failed", "skipped", "insufficient_description",
    )}
    return JobHuntResponse(
        preferences=search.preferences,
        providers=search.providers,
        retrieved=search.retrieved,
        duplicates_removed=search.duplicates_removed,
        filtered_out=search.filtered_out,
        invalid_records=search.invalid_records,
        geographic_rejections=search.geographic_rejections,
        returned=search.returned,
        offers=rank_offers(offers),
        metadata=JobHuntMetadata(
            provider=config.provider, model=config.model, max_offers=request.max_offers,
            concurrency=concurrency, model_calls=budget.used, model_call_limit=budget.limit,
            remaining_model_calls=budget.limit - budget.used,
            job_provider_request_limit=MAX_PROVIDER_REQUESTS,
            elapsed_ms=round((loop.time() - start) * 1000),
            partial_failure=search.partial_failure or bool(counts["failed"]) or stop is not None,
            stop_reason=stop,
            **counts,
        ),
    )
