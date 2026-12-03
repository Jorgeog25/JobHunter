from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..compatibility.diagnostics import ProviderDiagnostic
from ..compatibility.schemas import CompatibilityResponse, Provider
from ..compatibility.scoring import AssessmentReason
from ..jobs.descriptions import DescriptionQuality
from ..jobs.schemas import Job, ProviderReport, SearchPreferences

OfferStatus = Literal["evaluated", "failed", "skipped", "insufficient_description"]
StopReason = Literal["deadline_exceeded", "model_rate_limited", "model_budget_exhausted"]
OfferReason = Literal[
    "offer_limit", "description_missing", "no_assessable_requirements",
    "invalid_assessment", "model_error", "model_timeout",
    "deadline_exceeded", "model_rate_limited", "model_budget_exhausted",
]


class JobHuntRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    cv_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    max_offers: Annotated[int, Field(strict=True, ge=1, le=5)] = 3
    consent_to_share_with: Literal["groq", "gemini"] | None = None


class JobHuntOffer(BaseModel):
    job: Job
    status: OfferStatus
    description_quality: DescriptionQuality
    warnings: list[Literal["partial_description"]] = Field(default_factory=list)
    reason: OfferReason | None = None
    assessment_reason: AssessmentReason | None = None
    provider_error: ProviderDiagnostic | None = None
    compatibility: CompatibilityResponse | None = None
    rank: int | None = None


class JobHuntMetadata(BaseModel):
    provider: Provider
    model: str
    max_offers: int
    concurrency: int
    model_calls: int
    model_call_limit: int
    remaining_model_calls: int
    job_provider_request_limit: int
    elapsed_ms: int
    evaluated: int
    failed: int
    skipped: int
    insufficient_description: int
    partial_failure: bool
    stop_reason: StopReason | None = None


class JobHuntResponse(BaseModel):
    preferences: SearchPreferences
    providers: list[ProviderReport]
    retrieved: int
    duplicates_removed: int
    filtered_out: int = 0
    invalid_records: int = 0
    geographic_rejections: int = 0
    returned: int = 0
    offers: list[JobHuntOffer]
    metadata: JobHuntMetadata
