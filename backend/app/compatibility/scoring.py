import re
import unicodedata
from enum import StrEnum

from .schemas import Category, Requirement

WEIGHTS = {
    Category.TECHNICAL_SKILLS: 40,
    Category.PROFESSIONAL_EXPERIENCE: 25,
    Category.EDUCATION: 15,
    Category.LANGUAGES: 10,
    Category.OTHER_REQUIREMENTS: 10,
}
PDF_PUNCTUATION = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "‐": "-", "‑": "-", "\u00ad": None,
})


class AssessmentReason(StrEnum):
    OUTPUT_SCHEMA_INVALID = "output_schema_invalid"
    OUTPUT_LIMIT_REACHED = "output_limit_reached"
    TURN_LIMIT_EXCEEDED = "turn_limit_exceeded"
    OUTPUT_MISSING = "output_missing"
    SUMMARY_EMPTY = "summary_empty"
    REQUIREMENT_NAME_EMPTY = "requirement_name_empty"
    JOB_EVIDENCE_UNVERIFIED = "job_evidence_unverified"
    CV_EVIDENCE_UNVERIFIED = "cv_evidence_unverified"
    DUPLICATE_CONFLICT = "duplicate_conflict"


class InvalidAssessment(ValueError):
    def __init__(self, reason: AssessmentReason) -> None:
        self.reason = reason
        super().__init__(reason.value)


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def source_text(text: str) -> str:
    return normalized(text.translate(PDF_PUNCTUATION))


def quote_is_present(quote: str, source: str) -> bool:
    quote = source_text(quote)
    if len(quote) >= 2 and quote[0] == quote[-1] and quote[0] in {"'", '"'}:
        quote = quote[1:-1].strip()
    if not quote:
        return False
    before = r"(?<!\w)" if quote[0].isalnum() else ""
    after = r"(?!\w)" if quote[-1].isalnum() else ""
    return re.search(before + re.escape(quote) + after, source) is not None


def verify_requirements(
    requirements: list[Requirement], cv_text: str, job_description: str
) -> list[Requirement]:
    cv = source_text(cv_text)
    job = source_text(job_description)
    unique: dict[str, Requirement] = {}
    for requirement in requirements:
        key = normalized(requirement.requirement).rstrip(" .;:")
        if not key:
            raise InvalidAssessment(AssessmentReason.REQUIREMENT_NAME_EMPTY)
        if not quote_is_present(requirement.job_evidence, job):
            raise InvalidAssessment(AssessmentReason.JOB_EVIDENCE_UNVERIFIED)
        if requirement.status != "unknown" and not quote_is_present(requirement.cv_evidence, cv):
            raise InvalidAssessment(AssessmentReason.CV_EVIDENCE_UNVERIFIED)
        if requirement.status == "unknown":
            requirement = requirement.model_copy(update={"cv_evidence": ""})

        previous = unique.get(key)
        if previous is None:
            unique[key] = requirement
            continue
        if previous.category != requirement.category or previous.status != requirement.status:
            raise InvalidAssessment(AssessmentReason.DUPLICATE_CONFLICT)
        if requirement.priority == "required":
            unique[key] = requirement
    return list(unique.values())


def calculate_scores(requirements: list[Requirement]) -> tuple[float, float]:
    applicable_weight = 0
    matches = 0.0
    verified = 0.0
    for category, weight in WEIGHTS.items():
        items = [item for item in requirements if item.category == category]
        if not items:
            continue
        applicable_weight += weight
        matches += weight * sum(item.status == "met" for item in items) / len(items)
        verified += weight * sum(item.status != "unknown" for item in items) / len(items)
    if not applicable_weight:
        return 0.0, 0.0
    return round(matches * 100 / applicable_weight, 2), round(verified * 100 / applicable_weight, 2)
