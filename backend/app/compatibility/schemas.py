from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Provider = Literal["groq", "gemini", "ollama"]


class Category(StrEnum):
    TECHNICAL_SKILLS = "technical_skills"
    PROFESSIONAL_EXPERIENCE = "professional_experience"
    EDUCATION = "education"
    LANGUAGES = "languages"
    OTHER_REQUIREMENTS = "other_requirements"


class RequirementClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement: str
    category: Category
    status: Literal["met", "not_met", "unknown"]


class ProposedRequirement(RequirementClaim):
    priority: Literal["required", "preferred", "inferred"]
    job_id: str
    cv_id: str


class Requirement(RequirementClaim):
    priority: Literal["required", "preferred"] | None
    origin: Literal["explicit", "inferred"] = "explicit"
    job_evidence: str
    cv_evidence: str


class AgentAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: list[ProposedRequirement]


class CompatibilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    cv_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50_000)]
    job_description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=25_000)
    ]
    consent_to_share_with: Literal["groq", "gemini"] | None = None


class CompatibilityResponse(BaseModel):
    requirements: list[Requirement]
    strengths: list[str]
    recommendations: list[str]
    summary: str
    compatibility_score: Annotated[float, Field(ge=0, le=100)]
    evidence_coverage_score: Annotated[float, Field(ge=0, le=100)]
    unmet_required_requirements: list[Requirement]
    provider: Provider
    model: str
    execution_time_ms: Annotated[int, Field(ge=0)]
