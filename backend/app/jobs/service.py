import asyncio
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from secrets import token_urlsafe
from time import monotonic

from httpx import AsyncClient

from .adapters import SPANISH_CITIES, JobAdapter, Position, ProviderFailure, ProviderPage, Scope
from .config import Sources
from .filtering import add_source, filter_job, job_keys, listing_source
from .geography import assess_geography, target_countries
from .schemas import Filter, Job, ProviderReport, SearchPreferences, SearchResponse, Source

CACHE_TTL_SECONDS = 600
MAX_CACHE_ENTRIES = 128
MAX_PAGES = 10
MAX_PROVIDER_REQUESTS = 3


@dataclass(frozen=True)
class Stream:
    provider: Source
    scope: Scope
    position: Position = None


@dataclass(frozen=True)
class Continuation:
    preferences: SearchPreferences
    streams: tuple[Stream, ...]
    seen: dict[tuple[str, ...], int]
    groups: tuple[Job, ...]
    page: int


class CursorExpired(ValueError):
    pass


class SearchService:
    def __init__(self) -> None:
        self.pages: OrderedDict[tuple, tuple[float, ProviderPage]] = OrderedDict()
        self.cursors: OrderedDict[str, tuple[float, Continuation]] = OrderedDict()
        self.lock = {"adzuna": asyncio.Lock(), "jobicy": asyncio.Lock()}
        self.last_request: dict[Source, float] = {}
        self.blocked_until: dict[Source, float] = {}
        self.adzuna_requests: deque[float] = deque()

    def remember(self, cache: OrderedDict, key, value) -> None:
        cache[key] = (monotonic() + CACHE_TTL_SECONDS, value)
        cache.move_to_end(key)
        while len(cache) > MAX_CACHE_ENTRIES:
            cache.popitem(last=False)

    def read(self, cache: OrderedDict, key):
        stored = cache.get(key)
        if stored is None:
            return None
        expiry, value = stored
        if expiry <= monotonic():
            del cache[key]
            return None
        cache.move_to_end(key)
        return value

    async def fetch(
        self, client: AsyncClient, sources: Sources, stream: Stream,
        preferences: SearchPreferences,
    ) -> ProviderPage:
        adapter: JobAdapter | None = sources.adzuna if stream.provider == "adzuna" else sources.jobicy
        if adapter is None:
            raise ProviderFailure("not_configured")
        # A credential change invalidates cached Adzuna pages.
        key = (stream, preferences, sources.adzuna if stream.provider == "adzuna" else None)
        async with asyncio.timeout(12):
            async with self.lock[stream.provider]:
                cached = self.read(self.pages, key)
                if cached is not None:
                    return cached
                now = monotonic()
                if now < self.blocked_until.get(stream.provider, 0):
                    raise ProviderFailure("rate_limited")
                if stream.provider == "adzuna":
                    while self.adzuna_requests and self.adzuna_requests[0] <= now - 86_400:
                        self.adzuna_requests.popleft()
                    if len(self.adzuna_requests) >= sources.adzuna_daily_limit:
                        raise ProviderFailure("rate_limited")
                interval = sources.adzuna_interval if stream.provider == "adzuna" else 1
                wait = self.last_request.get(stream.provider, -interval) + interval - now
                if wait > 2:
                    raise ProviderFailure("rate_limited")
                if wait > 0:
                    await asyncio.sleep(wait)
                now = monotonic()
                self.last_request[stream.provider] = now
                if stream.provider == "adzuna":
                    self.adzuna_requests.append(now)
                try:
                    page = await adapter.fetch(client, preferences, stream.scope, stream.position)
                except ProviderFailure as error:
                    if error.retry_after:
                        self.blocked_until[stream.provider] = monotonic() + error.retry_after
                    raise
                self.remember(self.pages, key, page)
                return page

    def start(
        self, preferences: SearchPreferences, sources: Sources
    ) -> Continuation:
        streams: list[Stream] = []
        if sources.adzuna_enabled and preferences.modalities != ("remote",):
            targets = target_countries(preferences.countries, preferences.regions)
            countries = tuple(country for country in ("ES", "FR") if not targets or country in targets)
            if preferences.city:
                city_country = "ES" if preferences.city in SPANISH_CITIES else "FR"
                countries = tuple(country for country in countries if country == city_country)
            streams.extend(Stream("adzuna", country) for country in countries)
        if sources.jobicy is not None and (not preferences.modalities or "remote" in preferences.modalities):
            streams.append(Stream("jobicy", "remote"))
        return Continuation(preferences, tuple(streams), {}, (), 1)

    def resume(self, cursor: str) -> Continuation:
        state = self.read(self.cursors, cursor)
        if state is None:
            raise CursorExpired
        return state

    async def search(self, sources: Sources, state: Continuation) -> SearchResponse:
        preferences = state.preferences

        async def collect(client: AsyncClient, stream: Stream):
            try:
                return await self.fetch(client, sources, stream, preferences)
            except TimeoutError:
                return ProviderFailure("timeout")
            except ProviderFailure as error:
                return error

        streams = state.streams[:MAX_PROVIDER_REQUESTS]
        async with AsyncClient(timeout=6, follow_redirects=False, trust_env=False) as client:
            pages = await asyncio.gather(*(collect(client, stream) for stream in streams))

        reports: list[ProviderReport] = []
        continuing: list[Stream] = []
        seen = dict(state.seen)
        groups = list(state.groups)
        first_new_group = len(groups)
        updated_groups: set[int] = set()
        excluded_listings: list[Job] = []
        retrieved = duplicates = successes = 0
        filtered_out = invalid_records = geographic_rejections = 0
        targets = target_countries(preferences.countries, preferences.regions)
        now = datetime.now(timezone.utc)
        for stream, page in zip(streams, pages, strict=True):
            if isinstance(page, ProviderFailure):
                retrieved += page.invalid_records
                invalid_records += page.invalid_records
                reports.append(ProviderReport(provider=stream.provider, scope=stream.scope, status=page.status))
                if page.status in {"timeout", "rate_limited", "unavailable"}:
                    continuing.append(stream)
                continue
            successes += 1
            retrieved += page.retrieved
            invalid_records += page.retrieved - len(page.jobs)
            if page.next_position is not None:
                continuing.append(Stream(stream.provider, stream.scope, page.next_position))
            applied = set(page.report.applied_filters)
            unverified: set[Filter] = set()
            local_filters: set[Filter] = set()
            if preferences.countries:
                local_filters.add("country")
            if preferences.regions:
                local_filters.add("region")
            if preferences.alternative_titles:
                local_filters.add("alternative_titles")
                applied.add("alternative_titles")
            if preferences.city:
                local_filters.add("city")
            if preferences.modalities:
                local_filters.add("modality")
            if preferences.experience:
                local_filters.add("experience")
            if preferences.max_age_days is not None:
                local_filters.add("max_age_days")
            for job in page.jobs:
                geography = assess_geography(job.remote_eligibility, job.country, targets)
                job = job.model_copy(update={"geographic_eligibility": geography})
                if geography == "incompatible":
                    excluded_listings.append(job)
                    geographic_rejections += 1
                    filtered_out += 1
                    if preferences.countries:
                        applied.add("country")
                    if preferences.regions:
                        applied.add("region")
                    continue
                filtered = filter_job(job, preferences, page.report, now)
                if filtered is None:
                    filtered_out += 1
                    continue
                unverified.update(filtered.unverified_filters)
                applied.update(local_filters.difference(filtered.unverified_filters))
                keys = job_keys(filtered)
                index = min((seen[key] for key in keys if key in seen), default=None)
                source = listing_source(filtered)
                if index is not None:
                    duplicates += 1
                    original = groups[index]
                    groups[index] = add_source(original, source)
                    if groups[index] is not original and index < first_new_group:
                        updated_groups.add(index)
                else:
                    index = len(groups)
                    groups.append(filtered.model_copy(update={"sources": (source,)}))
                for key in keys:
                    seen.setdefault(key, index)
            reports.append(page.report.model_copy(update={
                "applied_filters": sorted(applied), "unverified_filters": sorted(unverified),
            }))

        for listing in excluded_listings:
            index = min((seen[key] for key in job_keys(listing) if key in seen), default=None)
            if index is not None:
                original = groups[index]
                groups[index] = add_source(original, listing_source(listing))
                if groups[index] is not original and index < first_new_group:
                    updated_groups.add(index)

        cursor = None
        if successes and continuing and state.page < MAX_PAGES:
            cursor = token_urlsafe(24)
            self.remember(self.cursors, cursor, Continuation(
                preferences, tuple(continuing), seen, tuple(groups), state.page + 1,
            ))
        jobs = groups[first_new_group:]
        return SearchResponse(
            preferences=preferences, jobs=jobs, providers=reports, retrieved=retrieved,
            duplicates_removed=duplicates, returned=len(jobs),
            partial_failure=0 < successes < len(reports), next_cursor=cursor,
            filtered_out=filtered_out, invalid_records=invalid_records,
            geographic_rejections=geographic_rejections,
            source_updates=[groups[index] for index in sorted(updated_groups)],
        )


shared_search_service = SearchService()
