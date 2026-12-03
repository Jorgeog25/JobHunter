import logging

from fastapi import APIRouter, HTTPException, Response
from openai import APIError, APIResponseValidationError, APIStatusError, APITimeoutError, OpenAIError, RateLimitError

from ..compatibility.agent import analyze
from ..compatibility.providers import ConfigurationError, ConsentRequired, ProviderConfig, load_provider
from ..compatibility.schemas import CompatibilityRequest, CompatibilityResponse
from ..compatibility.scoring import InvalidAssessment

router = APIRouter(prefix="/api/analysis", tags=["Analysis"])
logger = logging.getLogger(__name__)

SAFE_UPSTREAM_CODES = frozenset({
    "context_length_exceeded", "invalid_api_key", "invalid_json_schema",
    "invalid_request_error", "invalid_value", "json_validate_failed",
    "model_not_found", "model_decommissioned", "organization_restricted",
    "rate_limit_exceeded", "schema_validation_failed", "unsupported_parameter",
})


def safe_upstream_code(error: Exception) -> str:
    if not isinstance(error, APIError):
        return "unavailable"
    if error.code is None:
        return "unavailable"
    if isinstance(error.code, str) and error.code in SAFE_UPSTREAM_CODES:
        return error.code
    return "unrecognized"


def log_analysis_failure(config: ProviderConfig, error: Exception) -> None:
    # SDK exceptions can contain the provider response and submitted data.
    original = error.__cause__ if isinstance(error, InvalidAssessment) else None
    diagnostic = original if original is not None else error
    status = (
        diagnostic.status_code
        if isinstance(diagnostic, (APIStatusError, APIResponseValidationError))
        else "unavailable"
    )
    logger.warning(
        "Compatibility analysis failed exception_type=%s provider=%s model=%r "
        "upstream_status=%s reason=%s upstream_code=%s",
        type(diagnostic).__name__,
        config.provider,
        config.model,
        status,
        error.reason.value if isinstance(error, InvalidAssessment) else "unavailable",
        safe_upstream_code(diagnostic),
    )


@router.post("/compatibility")
async def compatibility(
    request: CompatibilityRequest, response: Response
) -> CompatibilityResponse:
    try:
        config = load_provider(request.consent_to_share_with)
    except ConsentRequired as error:
        raise HTTPException(403, str(error)) from None
    except ConfigurationError as error:
        raise HTTPException(503, str(error)) from None

    try:
        assessment = await analyze(request, config)
    except RateLimitError as error:
        log_analysis_failure(config, error)
        raise HTTPException(429, "The provider rate limit or quota was reached.") from None
    except (APITimeoutError, TimeoutError) as error:
        log_analysis_failure(config, error)
        raise HTTPException(504, "The compatibility analysis timed out.") from None
    except InvalidAssessment as error:
        log_analysis_failure(config, error)
        raise HTTPException(502, "The provider returned an invalid assessment.") from None
    except OpenAIError as error:
        log_analysis_failure(config, error)
        raise HTTPException(502, "The configured provider could not complete the assessment.") from None
    response.headers["Cache-Control"] = "no-store"
    return assessment
