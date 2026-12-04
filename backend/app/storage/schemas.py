from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from ..compatibility.schemas import CompatibilityResponse
from ..jobs.schemas import Experience, Filter, Job, JobSource, Modality, ProviderReport, SearchPreferences
from ..workflows.schemas import JobHuntOffer, JobHuntResponse, OfferReason, OfferStatus

ApplicationStatus = Literal["saved", "applied", "interview", "offer", "rejected", "withdrawn"]
Note = Annotated[str, Field(max_length=4000)]
T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    limit: int
    offset: int
    total: int


class SaveSource(JobSource):
    model_config = ConfigDict(extra="forbid")

    @field_validator("source_url", "application_url")
    @classmethod
    def validate_urls(cls, value: str | None) -> str | None:
        return Job.preserve_provider_url(value)

    @field_validator("provider_id")
    @classmethod
    def validate_identity(cls, value: str) -> str:
        if not value.strip() or len(value) > 400:
            raise ValueError("Invalid source identity.")
        return value


class SaveJob(SaveSource):
    title: str
    company: str | None = None
    location: str | None = None
    modality: Modality | None = None
    experience: Experience | None = None
    published_at: datetime | None = None
    unverified_filters: tuple[Filter, ...] = ()
    sources: Annotated[tuple[SaveSource, ...], Field(max_length=100)] = ()

    @field_validator("title")
    @classmethod
    def nonempty_label(cls, value: str) -> str:
        if not value.strip() or len(value) > 400:
            raise ValueError("Invalid job label.")
        return value


class SaveAssessment(CompatibilityResponse):
    model_config = ConfigDict(extra="forbid")


class SaveRunOffer(JobHuntOffer):
    model_config = ConfigDict(extra="forbid")

    job: SaveJob
    compatibility: SaveAssessment | None = None
    rank: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def validate_assessment_state(self):
        if (self.status == "evaluated") != (self.compatibility is not None):
            raise ValueError("Only evaluated offers have scores.")
        if self.rank is not None and self.status != "evaluated":
            raise ValueError("Only evaluated offers can be ranked.")
        return self


class SaveRunResult(JobHuntResponse):
    model_config = ConfigDict(extra="forbid")
    offers: Annotated[list[SaveRunOffer], Field(max_length=60)]


class SaveRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persist: StrictBool = Field(description="Set true to store this workflow result locally.")
    include_cv_evidence: StrictBool = Field(
        default=False, description="Set true to separately consent to storing bounded CV excerpts.",
    )
    result: SaveRunResult

    @field_validator("persist")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit persistence consent is required.")
        return value


class EvidenceRecord(BaseModel):
    requirement: str
    excerpt: str


class AssessmentRecord(BaseModel):
    run_id: int
    job_id: int
    status: Literal["evaluated", "failed"]
    compatibility_score: float | None
    evidence_coverage_score: float | None
    unmet_required_count: int | None
    scoring_algorithm_version: str
    diagnostics: dict[str, str | int] | None
    cv_evidence: list[EvidenceRecord] | None
    created_at: datetime


class SavedJob(BaseModel):
    id: int
    job: Job
    created_at: datetime
    updated_at: datetime


class SavedJobDetail(SavedJob):
    assessments: list[AssessmentRecord]


class RunRecord(BaseModel):
    id: int
    preferences: SearchPreferences
    providers: list[ProviderReport]
    metrics: dict[str, int | str | bool | None]
    includes_cv_evidence: bool
    created_at: datetime


class RunOfferRecord(BaseModel):
    job: SavedJob
    position: int
    status: OfferStatus
    rank: int | None
    description_quality: Literal["full", "partial", "missing"]
    reason: OfferReason | None
    assessment: AssessmentRecord | None


class RunDetail(RunRecord):
    offers: list[RunOfferRecord]


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: Annotated[int, Field(gt=0, le=2**63 - 1)]
    status: ApplicationStatus = "saved"
    notes: Note = ""


class ApplicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ApplicationStatus | None = None
    notes: Note | None = None

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set or any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Supply a status, notes, or both.")
        return self


class ApplicationStatusChange(BaseModel):
    status: ApplicationStatus
    changed_at: datetime


class ApplicationRecord(BaseModel):
    id: int
    job_id: int
    status: ApplicationStatus
    notes: str
    created_at: datetime
    updated_at: datetime


class ApplicationDetail(ApplicationRecord):
    status_history: list[ApplicationStatusChange]
