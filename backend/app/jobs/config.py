from dataclasses import dataclass

from ..compatibility.providers import environment_settings
from .adapters import AdzunaAdapter, JobicyAdapter


@dataclass(frozen=True)
class Sources:
    jobicy: JobicyAdapter | None = None
    adzuna_enabled: bool = False
    adzuna: AdzunaAdapter | None = None
    adzuna_daily_limit: int = 0
    adzuna_interval: int = 2


def load_sources() -> Sources:
    settings = environment_settings()
    jobicy = JobicyAdapter() if settings.get("JOBS_JOBICY_ENABLED") == "1" else None
    enabled = settings.get("JOBS_ADZUNA_ENABLED") == "1"
    if not enabled or settings.get("JOBS_ADZUNA_FREE_PERSONAL_USE_CONFIRMED") != "1":
        return Sources(jobicy=jobicy, adzuna_enabled=enabled)
    app_id = (settings.get("ADZUNA_APP_ID") or "").strip()
    app_key = (settings.get("ADZUNA_APP_KEY") or "").strip()
    try:
        daily = int(settings.get("ADZUNA_DAILY_REQUEST_LIMIT") or "")
        interval = int(settings.get("ADZUNA_MIN_INTERVAL_SECONDS") or "2")
    except ValueError:
        return Sources(jobicy=jobicy, adzuna_enabled=True)
    if not app_id or not app_key or not 1 <= daily <= 1000 or not 1 <= interval <= 86_400:
        return Sources(jobicy=jobicy, adzuna_enabled=True)
    return Sources(jobicy, True, AdzunaAdapter(app_id, app_key), daily, interval)
