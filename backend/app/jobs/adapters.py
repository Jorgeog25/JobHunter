import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal, Protocol

import httpx
from pydantic import TypeAdapter, ValidationError

from .descriptions import job_description
from .schemas import HTTP_URL, Country, Experience, Filter, Job, ProviderReport, SearchPreferences, Source

Scope = Literal["ES", "FR", "remote"]
Position = int | str | None
PAGE_SIZE = 20
MAX_RESPONSE_BYTES = 2_000_000
ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs"
JOBICY_URL = "https://jobicy.com/api/jobs"
LEVELS: dict[Experience, str] = {
    "entry_level": "entry-level", "junior": "junior", "mid_level": "midweight",
    "senior": "senior", "director": "director",
}
SPANISH_CITIES = {"Madrid", "Barcelona", "Valencia", "Málaga", "Sevilla", "Bilbao", "Zaragoza"}
DATE = TypeAdapter(datetime)


class ProviderFailure(Exception):
    def __init__(self, status: str, retry_after: float = 0, invalid_records: int = 0) -> None:
        super().__init__(status)
        self.status = status
        self.retry_after = retry_after
        self.invalid_records = invalid_records


@dataclass(frozen=True)
class ProviderPage:
    jobs: tuple[Job, ...]
    retrieved: int
    next_position: Position
    report: ProviderReport


class JobAdapter(Protocol):
    name: Source

    async def fetch(
        self, client: httpx.AsyncClient, preferences: SearchPreferences,
        scope: Scope, position: Position,
    ) -> ProviderPage: ...


async def get_json(
    client: httpx.AsyncClient, url: str, params: dict[str, str | int]
) -> dict[str, Any]:
    try:
        async with client.stream("GET", url, params=params) as response:
            if response.status_code in {429, 503}:
                raise ProviderFailure(
                    "rate_limited" if response.status_code == 429 else "unavailable",
                    retry_after=retry_delay(response.headers.get("Retry-After", "")),
                )
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=65_536):
                if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise ProviderFailure("invalid_response")
                body.extend(chunk)
    except httpx.TimeoutException:
        raise ProviderFailure("timeout") from None
    except httpx.HTTPError:
        raise ProviderFailure("unavailable") from None
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        raise ProviderFailure("invalid_response") from None
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise ProviderFailure("invalid_response")
    return payload


def retry_delay(value: str) -> float:
    if re.fullmatch(r"[0-9]{1,10}", value):
        return max(1, int(value))
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is not None:
            return max(1, (retry_at - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, OverflowError):
        pass
    return 60


def published(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        date = DATE.validate_python(value)
    except ValidationError:
        return None
    return date if date.tzinfo is not None else None


def text_field(value: Any) -> str | None:
    return value.strip()[:400] or None if isinstance(value, str) else None


def identifier(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    return text_field(str(value)) if isinstance(value, (str, int)) else None


def to_job(**fields: Any) -> Job | None:
    if not fields.get("provider_id") or not fields.get("title"):
        return None
    try:
        return Job.model_validate(fields)
    except ValidationError:
        return None


@dataclass(frozen=True)
class AdzunaAdapter:
    app_id: str = field(repr=False)
    app_key: str = field(repr=False)
    name: Source = field(default="adzuna", init=False)

    async def fetch(self, client, preferences, scope, position) -> ProviderPage:
        page = position if isinstance(position, int) else 1
        country: Country = "ES" if scope == "ES" else "FR"
        params = {
            "app_id": self.app_id, "app_key": self.app_key, "results_per_page": PAGE_SIZE,
        }
        applied: list[Filter] = ["country"] if preferences.countries else []
        if preferences.keywords:
            parameter = "what_and" if len(preferences.keywords) > 1 else "what"
            params[parameter] = " ".join(preferences.keywords)
            applied.append("keywords")
        if preferences.alternative_titles:
            params["what_or"] = " ".join(dict.fromkeys(" ".join(preferences.alternative_titles).split()))
        if preferences.city:
            params["where"] = preferences.city
            applied.append("city")
        if preferences.max_age_days is not None:
            params["max_days_old"] = preferences.max_age_days
            applied.append("max_age_days")
        payload = await get_json(client, f"{ADZUNA_URL}/{country.lower()}/search/{page}", params)
        rows = payload.get("results")
        total = payload.get("count")
        if not isinstance(rows, list) or type(total) is not int or total < 0:
            raise ProviderFailure("invalid_response")
        jobs = []
        for row in rows[:PAGE_SIZE]:
            if not isinstance(row, dict):
                continue
            company = row.get("company")
            location = row.get("location")
            description, quality = job_description(row.get("description"), "partial")
            job = to_job(
                provider=self.name, provider_id=identifier(row.get("id")),
                attribution="Adzuna", attribution_url=f"https://www.adzuna.{country.lower()}/",
                source_url=row.get("redirect_url"), title=text_field(row.get("title")),
                company=text_field(company.get("display_name")) if isinstance(company, dict) else None,
                location=text_field(location.get("display_name")) if isinstance(location, dict) else None,
                country=country, published_at=published(row.get("created")),
                description=description, description_quality=quality,
            )
            if job:
                jobs.append(job)
        if rows and not jobs:
            raise ProviderFailure("invalid_response", invalid_records=len(rows))
        return ProviderPage(
            tuple(jobs), len(rows), page + 1 if rows and page * PAGE_SIZE < total else None,
            ProviderReport(provider=self.name, scope=scope, status="ok", applied_filters=applied),
        )


class JobicyAdapter:
    name: Source = "jobicy"

    async def fetch(self, client, preferences, scope, position) -> ProviderPage:
        params: dict[str, str | int] = {"count": PAGE_SIZE, "industry": "engineering"}
        applied: list[Filter] = ["modality"] if preferences.modalities else []
        keywords = " ".join(preferences.keywords)
        alternatives = ",".join(
            f'{keywords} "{title}"'.strip() for title in preferences.alternative_titles
        )
        tag = alternatives if 2 <= len(alternatives) <= 140 else keywords
        if tag:
            params["tag"] = tag
        if keywords:
            applied.append("keywords")
        if preferences.experience:
            params["level"] = LEVELS[preferences.experience]
            applied.append("experience")
        if isinstance(position, str):
            params["cursor"] = position
        payload = await get_json(client, JOBICY_URL, params)
        rows = payload.get("jobs")
        next_position = payload.get("nextCursor")
        if not isinstance(rows, list) or (
            next_position is not None
            and (not isinstance(next_position, str) or not 1 <= len(next_position) <= 4096)
        ):
            raise ProviderFailure("invalid_response")
        jobs = []
        for row in rows[:PAGE_SIZE]:
            if not isinstance(row, dict):
                continue
            levels = row.get("jobLevelSlugs")
            experience = preferences.experience
            if isinstance(levels, list) and levels:
                matching_levels = [level for level, slug in LEVELS.items() if slug in levels]
                if experience not in matching_levels:
                    experience = next(iter(matching_levels), None)
            description, quality = job_description(row.get("jobDescription"), "full")
            if description is None:
                description, quality = job_description(row.get("jobExcerpt"), "partial")
            remote_label = row.get("jobGeo")
            if isinstance(remote_label, list) and all(isinstance(item, str) for item in remote_label):
                remote_label = ", ".join(remote_label)
            job = to_job(
                provider=self.name, provider_id=identifier(row.get("id")),
                attribution="Jobicy", attribution_url="https://jobicy.com/",
                source_url=row.get("url"), title=text_field(row.get("jobTitle")),
                company=text_field(row.get("companyName")), modality="remote",
                remote_eligibility=text_field(remote_label), experience=experience,
                published_at=published(row.get("pubDate")),
                description=description, description_quality=quality,
            )
            if job and HTTP_URL.validate_python(job.source_url).host in {
                "jobicy.com", "www.jobicy.com", "jobi.cy",
            }:
                jobs.append(job)
        if rows and not jobs:
            raise ProviderFailure("invalid_response", invalid_records=len(rows))
        return ProviderPage(
            tuple(jobs), len(rows), next_position if next_position != position else None,
            ProviderReport(provider=self.name, scope="remote", status="ok", applied_filters=applied),
        )
