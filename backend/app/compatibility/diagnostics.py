from typing import Literal

from openai import APIError, APIResponseValidationError, APIStatusError, APITimeoutError
from pydantic import BaseModel

SAFE_UPSTREAM_CODES = frozenset({
    "context_length_exceeded", "invalid_api_key", "invalid_json_schema",
    "invalid_request_error", "invalid_value", "json_validate_failed",
    "model_not_found", "model_decommissioned", "organization_restricted",
    "rate_limit_exceeded", "schema_validation_failed", "unsupported_parameter",
})


class ProviderDiagnostic(BaseModel):
    kind: Literal[
        "structured_output_rejected", "input_limit", "plan_or_permission", "rate_limit",
        "invalid_provider_response", "timeout", "connection_error", "upstream_error",
    ]
    exception_type: str
    upstream_status: int | None
    upstream_code: str


def provider_diagnostic(error: Exception) -> ProviderDiagnostic:
    status = error.status_code if isinstance(error, (APIStatusError, APIResponseValidationError)) else None
    code = "unavailable"
    if isinstance(error, APIError):
        candidate = error.code if error.code is not None else error.type
        if candidate is not None:
            code = candidate if isinstance(candidate, str) and candidate in SAFE_UPSTREAM_CODES else "unrecognized"
    kind = "upstream_error"
    if status == 429:
        kind = "rate_limit"
    elif status in {401, 403}:
        kind = "plan_or_permission"
    elif status == 413 or code == "context_length_exceeded":
        kind = "input_limit"
    elif code in {"invalid_json_schema", "json_validate_failed", "schema_validation_failed"}:
        kind = "structured_output_rejected"
    elif isinstance(error, APIResponseValidationError):
        kind = "invalid_provider_response"
    elif isinstance(error, (TimeoutError, APITimeoutError)):
        kind = "timeout"
    elif status is None and isinstance(error, APIError):
        kind = "connection_error"
    return ProviderDiagnostic(
        kind=kind, exception_type=type(error).__name__, upstream_status=status, upstream_code=code,
    )
