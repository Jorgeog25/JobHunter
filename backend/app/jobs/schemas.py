from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, field_validator, model_validator

from .descriptions import DescriptionQuality
from .geography import Country, Eligibility, Region

Source = Literal["adzuna", "jobicy"]
City = Literal[
    "Madrid", "Barcelona", "Valencia", "Málaga", "Sevilla", "Bilbao", "Zaragoza",
    "Paris", "Lyon", "Marseille", "Toulouse", "Bordeaux", "Lille", "Nantes", "Nice",
    "Strasbourg", "Montpellier", "Rennes",
]
Modality = Literal["remote", "hybrid", "on_site"]
Experience = Literal["entry_level", "junior", "mid_level", "senior", "director"]
Keyword = Literal[
    "software engineer", "software developer", "backend", "frontend", "full stack",
    "mobile", "flutter", "dart", "data engineer", "machine learning", "data science", "devops",
    "site reliability", "cloud", "security", "qa", "platform", "engineering",
    "python", "fastapi", "django", "java", "spring", "javascript", "typescript",
    "react", "next.js", "angular", "vue", "node.js", "c#", ".net", "c++",
    "go", "rust", "ruby", "php", "kotlin", "swift", "sql", "aws", "azure",
    "gcp", "docker", "kubernetes", "terraform", "scala", "spark", "golang",
]
Title = Literal[
    "software engineer", "software developer", "backend engineer", "backend developer",
    "frontend engineer", "frontend developer", "full stack engineer", "full stack developer",
    "flutter developer", "flutter engineer", "mobile developer", "mobile engineer",
    "android developer", "ios developer", "data engineer", "machine learning engineer",
    "devops engineer", "site reliability engineer", "platform engineer", "qa engineer",
]
Filter = Literal["keywords", "alternative_titles", "country", "region", "city", "modality", "experience", "max_age_days"]
HTTP_URL = TypeAdapter(HttpUrl)


class SearchPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    keywords: Annotated[tuple[Keyword, ...], Field(max_length=5)]
    countries: Annotated[tuple[Country, ...], Field(max_length=12)]
    city: City | None
    modalities: Annotated[tuple[Modality, ...], Field(max_length=3)]
    experience: Experience | None
    max_age_days: Annotated[int, Field(ge=1, le=90)] | None
    regions: Annotated[tuple[Region, ...], Field(max_length=4)] = ()
    alternative_titles: Annotated[tuple[Title, ...], Field(max_length=4)] = ()

    @field_validator("keywords", "countries", "modalities", "regions", "alternative_titles")
    @classmethod
    def remove_duplicates(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys(values))


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    cursor: Annotated[str, Field(min_length=20, max_length=100)] | None = None
    consent_to_share_with: Literal["groq", "gemini"] | None = None

    @model_validator(mode="after")
    def choose_query_or_cursor(self) -> "SearchRequest":
        if self.query is not None and not self.query.strip():
            raise ValueError("The search query is empty.")
        if (self.query is None) == (self.cursor is None):
            raise ValueError("Supply either query or cursor.")
        return self


class JobSource(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: Source
    provider_id: str
    attribution: str
    attribution_url: HttpUrl
    source_url: str
    application_url: str | None = None
    country: Country | None = None
    remote_eligibility: str | None = None
    geographic_eligibility: Eligibility = "unknown"


class Job(JobSource):
    model_config = ConfigDict(frozen=True)

    title: str
    company: str | None = None
    location: str | None = None
    modality: Modality | None = None
    experience: Experience | None = None
    published_at: datetime | None = None
    unverified_filters: tuple[Filter, ...] = ()
    description: str | None = Field(default=None, exclude=True, repr=False)
    description_quality: DescriptionQuality = Field(default="missing", exclude=True)
    sources: tuple[JobSource, ...] = ()

    @field_validator("source_url", "application_url")
    @classmethod
    def preserve_provider_url(cls, value: str | None) -> str | None:
        if value is not None:
            url = HTTP_URL.validate_python(value)
            if url.username or url.password or any(char.isspace() for char in value):
                raise ValueError("Invalid job URL.")
        return value


class ProviderReport(BaseModel):
    provider: Source
    scope: Literal["ES", "FR", "remote"]
    status: Literal["ok", "timeout", "rate_limited", "unavailable", "invalid_response", "not_configured"]
    applied_filters: list[Filter] = Field(default_factory=list)
    unverified_filters: list[Filter] = Field(default_factory=list)


class SearchResponse(BaseModel):
    preferences: SearchPreferences
    jobs: list[Job]
    providers: list[ProviderReport]
    retrieved: int
    duplicates_removed: int
    returned: int
    partial_failure: bool
    next_cursor: str | None
    filtered_out: int = 0
    invalid_records: int = 0
    geographic_rejections: int = 0
    source_updates: list[Job] = Field(default_factory=list)
