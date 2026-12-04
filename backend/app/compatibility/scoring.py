import re
import unicodedata
from enum import StrEnum

from .evidence_rules import explicitly_denies, mentions, needs_experience, requirement_terms, supports_match
from .passages import Passage
from .schemas import Category, ProposedRequirement, Requirement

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
ENGLISH = r"(?:english|anglais|inglés|ingles)"
ENGLISH_LEVEL = re.compile(
    rf"\b{ENGLISH}\b\s*[:(–-]?\s*(?:(?:level|minimum|at least|niveau|nivel)\s+)*([abc][12])\b"
    rf"|\b([abc][12])\b\s+(?:(?:level|in|or higher)\s+)*{ENGLISH}\b"
)
CEFR = re.compile(r"\b[abc][12]\b")
NO_ENGLISH = re.compile(
    rf"\b(?:no {ENGLISH}(?: proficiency| skills)?|(?:do not|don't|cannot|can't) speak {ENGLISH})"
    r"(?=\s*(?:[.!?,;]|$))"
)


class AssessmentReason(StrEnum):
    OUTPUT_SCHEMA_INVALID = "output_schema_invalid"
    OUTPUT_LIMIT_REACHED = "output_limit_reached"
    TURN_LIMIT_EXCEEDED = "turn_limit_exceeded"
    OUTPUT_MISSING = "output_missing"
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


def verify_requirements(
    requirements: list[ProposedRequirement], cv_passages: dict[str, Passage],
    job_passages: dict[str, Passage],
) -> list[Requirement]:
    unique: dict[str, Requirement] = {}
    for proposed in requirements:
        job = job_passages.get(proposed.job_id)
        cv = cv_passages.get(proposed.cv_id)
        if job is None:
            raise InvalidAssessment(AssessmentReason.JOB_EVIDENCE_UNVERIFIED)
        if proposed.cv_id and cv is None:
            raise InvalidAssessment(AssessmentReason.CV_EVIDENCE_UNVERIFIED)
        requirement = finalize_requirement(proposed, cv, job)
        key = normalized(requirement.requirement).rstrip(" .;:")

        previous = unique.get(key)
        if previous is None or (previous.origin == "inferred" and requirement.origin == "explicit"):
            unique[key] = requirement
            continue
        if requirement.origin == "inferred":
            continue
        if previous.category != requirement.category or previous.status != requirement.status:
            raise InvalidAssessment(AssessmentReason.DUPLICATE_CONFLICT)
        if requirement.priority == "required":
            unique[key] = requirement
    return list(unique.values())


def stated_english_level(evidence: str) -> str | None:
    levels = {first or second for first, second in ENGLISH_LEVEL.findall(evidence)}
    return next(iter(levels)) if len(levels) == 1 else None


def finalize_requirement(proposed: ProposedRequirement, cv: Passage | None, job: Passage) -> Requirement:
    if not normalized(proposed.requirement).rstrip(" .;:"):
        raise InvalidAssessment(AssessmentReason.REQUIREMENT_NAME_EMPTY)
    name = source_text(proposed.requirement)
    job_quote = source_text(job.text)
    terms = requirement_terms(name)
    anchors = mentions(terms, job_quote)
    if not anchors or (proposed.priority != "inferred" and len(anchors) != len(terms)):
        raise InvalidAssessment(AssessmentReason.JOB_EVIDENCE_UNVERIFIED)
    fields = proposed.model_dump(exclude={"job_id", "cv_id"})
    fields.update(job_evidence=job.text, cv_evidence=cv.text if cv else "")
    experience_category = proposed.category == Category.PROFESSIONAL_EXPERIENCE
    unsupported_experience = needs_experience(name, "", experience_category) and not needs_experience(
        "", job_quote, experience_category=False,
    )
    if proposed.priority == "inferred" or unsupported_experience:
        fields.update(origin="inferred", priority=None, status="unknown")
    else:
        cv_quote = source_text(cv.text) if cv else ""
        if proposed.category == Category.LANGUAGES and re.search(rf"\b{ENGLISH}\b", name):
            minimum = stated_english_level(job_quote)
            level = stated_english_level(cv_quote)
            if proposed.status == "not_met" and not (
                NO_ENGLISH.search(cv_quote) or (minimum and level and level < minimum)
            ):
                fields["status"] = "unknown"
            if proposed.status == "met" and (
                not mentions(terms, cv_quote) or NO_ENGLISH.search(cv_quote)
                or (minimum is not None and (level is None or level < minimum))
            ):
                fields["status"] = "unknown"
            if minimum is None and CEFR.search(name):
                fields["requirement"] = "English"
        elif proposed.status == "met" and not supports_match(
            terms, name, job_quote, cv_quote, bool(cv and cv.professional_context), experience_category,
            technical_category=proposed.category == Category.TECHNICAL_SKILLS,
        ):
            fields["status"] = "unknown"
        elif proposed.status == "not_met" and not explicitly_denies(
            terms, cv_quote, needs_experience(name, job_quote, experience_category),
        ):
            fields["status"] = "unknown"
    if fields["status"] == "unknown":
        fields["cv_evidence"] = ""
    return Requirement.model_validate(fields)


def describe_assessment(requirements: list[Requirement]) -> dict[str, str | list[str]]:
    explicit = [item for item in requirements if item.origin == "explicit"]
    matched = [item.requirement for item in explicit if item.status == "met"]
    gaps = [item.requirement for item in explicit if item.status == "not_met"]
    unknown = [item.requirement for item in explicit if item.status == "unknown"]
    return {
        "strengths": matched,
        "recommendations": [
            *(f"Review the confirmed gap: {name}." for name in gaps),
            *(f"Verify the evidence for: {name}." for name in unknown),
        ],
        "summary": (
            f"Explicit requirements: {len(matched)} met, {len(gaps)} not met, "
            f"{len(unknown)} unknown. Inferred criteria: {len(requirements) - len(explicit)}."
        ),
    }


def calculate_scores(requirements: list[Requirement]) -> tuple[float, float]:
    applicable_weight = 0
    matches = 0.0
    verified = 0.0
    for category, weight in WEIGHTS.items():
        items = [item for item in requirements if item.origin == "explicit" and item.category == category]
        if not items:
            continue
        applicable_weight += weight
        matches += weight * sum(item.status == "met" for item in items) / len(items)
        verified += weight * sum(item.status != "unknown" for item in items) / len(items)
    if not applicable_weight:
        return 0.0, 0.0
    return round(matches * 100 / applicable_weight, 2), round(verified * 100 / applicable_weight, 2)
