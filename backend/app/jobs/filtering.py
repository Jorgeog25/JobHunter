import re
import unicodedata
from datetime import datetime, timedelta
from hashlib import sha256
from typing import get_args
from urllib.parse import parse_qsl, urlencode, urlsplit

from .schemas import Filter, Job, JobSource, ProviderReport, SearchPreferences, Title


def normalized(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def job_keys(job: Job) -> set[tuple[str, ...]]:
    url = urlsplit(str(job.source_url))
    comparable_query = urlencode(sorted(
        (key, value) for key, value in parse_qsl(url.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
    ))
    keys = {
        ("id", job.provider, job.provider_id),
        ("url", url.netloc.lower(), url.path.rstrip("/"), comparable_query),
    }
    description = normalized(job.description or "")
    if job.company and len(description) >= 80:
        keys.add((
            "description", normalized(job.title), normalized(job.company),
            sha256(description.encode()).hexdigest(),
        ))
    return keys


def listing_source(job: Job) -> JobSource:
    return JobSource(**{name: getattr(job, name) for name in JobSource.model_fields})


def add_source(job: Job, source: JobSource) -> Job:
    if source in job.sources:
        return job
    verified = "verified" in {job.geographic_eligibility, source.geographic_eligibility}
    return job.model_copy(update={
        "sources": (*job.sources, source),
        "geographic_eligibility": "verified" if verified else "unknown",
        "unverified_filters": tuple(
            field for field in job.unverified_filters
            if not verified or field not in {"country", "region"}
        ),
    })


def title_matches(title: str, alternatives: tuple[str, ...]) -> bool:
    title = re.sub(r"[‐‑–—-]", " ", normalized(title))
    return any(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", title) for term in alternatives)


def requested_titles(query: str, preferences: SearchPreferences) -> tuple[str, ...]:
    explicit = (title for title in get_args(Title) if title_matches(query, (title,)))
    return tuple(dict.fromkeys((*preferences.alternative_titles, *explicit)))


def title_relevance(job: Job, titles: tuple[str, ...], preferences: SearchPreferences) -> tuple[int, int]:
    exact_title = int(title_matches(job.title, titles))
    keyword_matches = sum(title_matches(job.title, (keyword,)) for keyword in preferences.keywords)
    return -exact_title, -keyword_matches


def filter_job(
    job: Job, preferences: SearchPreferences, report: ProviderReport, now: datetime
) -> Job | None:
    unknown: list[Filter] = []
    if preferences.alternative_titles and not title_matches(job.title, preferences.alternative_titles):
        return None
    if job.geographic_eligibility == "unknown":
        if preferences.countries:
            unknown.append("country")
        if preferences.regions:
            unknown.append("region")
    if preferences.city and "city" not in report.applied_filters:
        unknown.append("city")
    if preferences.modalities and "modality" not in report.applied_filters:
        if job.modality is not None and job.modality not in preferences.modalities:
            return None
        if job.modality is None:
            unknown.append("modality")
    if preferences.experience:
        if job.experience is not None and job.experience != preferences.experience:
            return None
        if job.experience is None and "experience" not in report.applied_filters:
            unknown.append("experience")
    if preferences.max_age_days is not None:
        if job.published_at and job.published_at < now - timedelta(days=preferences.max_age_days):
            return None
        if job.published_at is None and "max_age_days" not in report.applied_filters:
            unknown.append("max_age_days")
    return job.model_copy(update={"unverified_filters": tuple(unknown)})
