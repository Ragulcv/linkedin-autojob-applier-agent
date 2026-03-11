from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SearchQuery:
    keywords: str
    location: str = ""


@dataclass(frozen=True)
class SearchFilters:
    easy_apply_only: bool = True
    posted_within: str = "week"
    remote: bool = False
    experience_level: tuple[str, ...] = ("entry", "associate", "mid-senior")


@dataclass(frozen=True)
class ProfileSettings:
    phone: str
    email: str
    years_experience: str
    city: str = ""
    linkedin_url: str = ""
    website_url: str = ""
    salary_expectation: str = ""
    resume_path: Path | None = None
    needs_visa_sponsorship: bool = False
    willing_to_relocate: bool = True
    authorized_to_work_in_us: bool = True


@dataclass(frozen=True)
class JobPreferences:
    min_salary: int | None = None
    preferred_company_size: str = "startup to mid-size"
    industries: tuple[str, ...] = ("tech", "fintech", "AI/ML", "SaaS")
    deal_breakers: tuple[str, ...] = ("requires 10+ years", "unpaid", "PHP only")


@dataclass(frozen=True)
class ApplySettings:
    max_applications_per_run: int = 5
    jobs_per_query: int = 10
    min_match_score: int = 60
    max_apply_steps: int = 8
    manual_review_on_unknown: bool = True
    pause_after_apply_min_seconds: float = 5.0
    pause_after_apply_max_seconds: float = 15.0


@dataclass(frozen=True)
class BrowserSettings:
    headed: bool = True
    slow_mo_ms: int = 0
    viewport_width: int = 1920
    viewport_height: int = 1080
    locale: str = "en-US"
    timezone_id: str = "America/New_York"
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    geolocation_latitude: float = 40.7128
    geolocation_longitude: float = -74.0060
    cookies_path: Path = Path("cookies/linkedin_session.json")
    artifacts_dir: Path = Path("artifacts")

    @property
    def screenshots_dir(self) -> Path:
        return self.artifacts_dir / "screenshots"

    @property
    def html_dir(self) -> Path:
        return self.artifacts_dir / "html"

    @property
    def logs_dir(self) -> Path:
        return self.artifacts_dir / "logs"


@dataclass(frozen=True)
class AppConfig:
    linkedin_email: str
    linkedin_password: str
    openai_api_key: str
    search_queries: tuple[SearchQuery, ...]
    filters: SearchFilters
    profile: ProfileSettings
    skills: tuple[str, ...]
    preferences: JobPreferences
    apply: ApplySettings
    browser: BrowserSettings
    database_path: Path = Path("db/jobs.db")
    log_level: str = "INFO"


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"Missing required environment variable: {name}")
    return value


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"Environment variable {name} must be an integer.") from exc


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError as exc:
        raise ConfigError(f"Environment variable {name} must be a float.") from exc


def _get_json_list(name: str, default: list[Any]) -> list[Any]:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Environment variable {name} must contain valid JSON.") from exc
    if not isinstance(parsed, list):
        raise ConfigError(f"Environment variable {name} must be a JSON list.")
    return parsed


def _load_search_queries() -> tuple[SearchQuery, ...]:
    default_queries = [
        {"keywords": "Software Engineer", "location": "San Francisco Bay Area"},
        {"keywords": "Full Stack Developer", "location": "Remote"},
        {"keywords": "Python Developer", "location": "New York"},
    ]
    raw_queries = _get_json_list("SEARCH_QUERIES_JSON", default_queries)
    queries: list[SearchQuery] = []
    for item in raw_queries:
        if not isinstance(item, dict) or not item.get("keywords"):
            raise ConfigError("Each search query must be an object with a non-empty 'keywords' field.")
        queries.append(SearchQuery(keywords=str(item["keywords"]).strip(), location=str(item.get("location", "")).strip()))
    if not queries:
        raise ConfigError("At least one search query is required.")
    return tuple(queries)


def _load_profile(linkedin_email: str) -> ProfileSettings:
    resume_path_str = os.getenv("PROFILE_RESUME_PATH", "").strip()
    resume_path = Path(resume_path_str).expanduser() if resume_path_str else None
    if resume_path is not None and not resume_path.exists():
        raise ConfigError(f"PROFILE_RESUME_PATH does not exist: {resume_path}")
    return ProfileSettings(
        phone=os.getenv("PROFILE_PHONE", "555-123-4567").strip(),
        email=os.getenv("PROFILE_EMAIL", linkedin_email).strip(),
        years_experience=os.getenv("PROFILE_YEARS_EXPERIENCE", "3").strip(),
        city=os.getenv("PROFILE_CITY", "").strip(),
        linkedin_url=os.getenv("PROFILE_LINKEDIN_URL", "").strip(),
        website_url=os.getenv("PROFILE_WEBSITE_URL", "").strip(),
        salary_expectation=os.getenv("PROFILE_SALARY_EXPECTATION", "").strip(),
        resume_path=resume_path,
        needs_visa_sponsorship=_get_bool("PROFILE_NEEDS_VISA_SPONSORSHIP", False),
        willing_to_relocate=_get_bool("PROFILE_WILLING_TO_RELOCATE", True),
        authorized_to_work_in_us=_get_bool("PROFILE_AUTHORIZED_TO_WORK_IN_US", True),
    )


def _load_filters() -> SearchFilters:
    posted_within = os.getenv("POSTED_WITHIN", "week").strip().lower()
    if posted_within not in {"day", "week", "month"}:
        raise ConfigError("POSTED_WITHIN must be one of: day, week, month.")
    levels = tuple(str(item).strip() for item in _get_json_list("EXPERIENCE_LEVELS_JSON", ["entry", "associate", "mid-senior"]) if str(item).strip())
    return SearchFilters(
        easy_apply_only=_get_bool("EASY_APPLY_ONLY", True),
        posted_within=posted_within,
        remote=_get_bool("REMOTE_ONLY", False),
        experience_level=levels,
    )


def load_config() -> AppConfig:
    linkedin_email = _require_env("LINKEDIN_EMAIL")
    linkedin_password = _require_env("LINKEDIN_PASSWORD")
    openai_api_key = _require_env("OPENAI_API_KEY")

    browser = BrowserSettings(
        headed=not _get_bool("HEADLESS", False),
        slow_mo_ms=_get_int("SLOW_MO_MS", 0),
    )

    config = AppConfig(
        linkedin_email=linkedin_email,
        linkedin_password=linkedin_password,
        openai_api_key=openai_api_key,
        search_queries=_load_search_queries(),
        filters=_load_filters(),
        profile=_load_profile(linkedin_email),
        skills=tuple(str(item).strip() for item in _get_json_list("SKILLS_JSON", ["Python", "JavaScript", "React", "Node.js", "AWS"]) if str(item).strip()),
        preferences=JobPreferences(
            min_salary=_get_int("MIN_SALARY", 100000),
            preferred_company_size=os.getenv("PREFERRED_COMPANY_SIZE", "startup to mid-size").strip(),
            industries=tuple(str(item).strip() for item in _get_json_list("INDUSTRIES_JSON", ["tech", "fintech", "AI/ML", "SaaS"]) if str(item).strip()),
            deal_breakers=tuple(str(item).strip() for item in _get_json_list("DEAL_BREAKERS_JSON", ["requires 10+ years", "unpaid", "PHP only"]) if str(item).strip()),
        ),
        apply=ApplySettings(
            max_applications_per_run=_get_int("MAX_APPLICATIONS_PER_RUN", 5),
            jobs_per_query=_get_int("JOBS_PER_QUERY", 10),
            min_match_score=_get_int("MIN_MATCH_SCORE", 60),
            pause_after_apply_min_seconds=_get_float("PAUSE_AFTER_APPLY_MIN_SECONDS", 5.0),
            pause_after_apply_max_seconds=_get_float("PAUSE_AFTER_APPLY_MAX_SECONDS", 15.0),
        ),
        browser=browser,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )

    if config.apply.pause_after_apply_min_seconds > config.apply.pause_after_apply_max_seconds:
        raise ConfigError("PAUSE_AFTER_APPLY_MIN_SECONDS cannot be greater than PAUSE_AFTER_APPLY_MAX_SECONDS.")

    if not config.profile.phone:
        raise ConfigError("PROFILE_PHONE is required for application forms.")

    return config
