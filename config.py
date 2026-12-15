"""Central configuration.

Values are read from Streamlit secrets first, then environment variables (a local
``.env`` is loaded if python-dotenv is installed). No secret has a default value
and none is ever printed or logged. ``self_check`` refuses to start a production
app that is misconfigured.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Mapping

__version__ = "2.0.0"

try:  # optional local convenience
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv absent
    pass

# ---------------------------------------------------------------------------
# Paths (pathlib; Windows-safe)
# ---------------------------------------------------------------------------
BASE_PATH = Path(__file__).resolve().parent
BASE_DIR = str(BASE_PATH)
DATA_DIR = str(BASE_PATH / "data")
SEED_DIR = str(BASE_PATH / "data" / "seed")
GEOJSON_DIR = str(BASE_PATH / "data" / "geojson")
CONTENT_DIR = BASE_PATH / "content"

STATE_REFERENCE_CSV = str(BASE_PATH / "data" / "seed" / "state_reference.csv")
RECOMMENDATIONS_CSV = str(BASE_PATH / "data" / "seed" / "state_geospatial_recommendations.csv")
STATES_GEOJSON = str(BASE_PATH / "data" / "geojson" / "india_states.geojson")
DISTRICTS_GEOJSON = str(BASE_PATH / "data" / "geojson" / "india_districts.geojson")

# Framework documents indexed by the Copilot (committed to the repo).
FRAMEWORK_DIR = str(BASE_PATH / "data" / "framework")
PDF_CHUNK_CHARS = 900
PDF_CHUNK_OVERLAP = 150

NULL_TOKEN = "NULL"

# Local-development defaults (never used in production: self_check forbids SQLite).
LOCAL_DATABASE_URL = "sqlite:///" + (BASE_PATH / "data" / "app.db").as_posix()
LOCAL_STORAGE_DIR = str(BASE_PATH / "storage")
DB_PATH = str(BASE_PATH / "data" / "app.db")  # v1 core/db.py; removed in WS-B

# ---------------------------------------------------------------------------
# v1 constants still used by v1 modules until they are retired (WS-G / WS-M).
# ---------------------------------------------------------------------------
READINESS_DIMENSIONS = [
    "Institutional & Governance",
    "Data Infrastructure & Standards",
    "Technology & Platforms",
    "Human Capacity & Skills",
    "Legal, Privacy & Sharing",
    "Applications & Citizen Services",
]
QUESTIONS_PER_DIMENSION = 4
MAX_SCORE_PER_QUESTION = 4
TIER_THRESHOLDS = {"Emerging": (0, 40), "Developing": (40, 70), "Advanced": (70, 100.0001)}

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
APP_ENVS = ("local", "production")

# Secrets required before a production app may start. GROQ_API_KEY is optional:
# the app is complete with AI off.
REQUIRED_IN_PRODUCTION = (
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "DATABASE_URL",
    "SUPABASE_STORAGE_BUCKET",
    "ADMIN_EMAILS",
    "PRIVACY_NOTICE_VERSION",
)

# Every key the app reads (documented in .env.example / secrets.toml.example).
ALL_KEYS = (
    "APP_ENV",
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "DATABASE_URL",
    "SUPABASE_STORAGE_BUCKET",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "GROQ_FALLBACK_MODEL",
    "LLM_DAILY_REQUEST_BUDGET",
    "LLM_PER_USER_DAILY",
    "LLM_RPM",
    "ADMIN_EMAILS",
    "PRIVACY_NOTICE_VERSION",
    "TELEMETRY_RETENTION_DAYS",
    "MAX_UPLOAD_MB",
    "SESSION_IDLE_MINUTES",
    "DEV_AUTH_BYPASS",
)

_TRUE = {"1", "true", "yes", "on"}


def _secrets_lookup(key: str):
    """Read one key from st.secrets; None if Streamlit or a secrets file is absent."""
    try:
        import streamlit as st

        if key in st.secrets:
            value = st.secrets[key]
            return None if value is None else str(value)
    except Exception:
        return None
    return None


def get(key: str, default: str | None = None, source: Mapping[str, str] | None = None):
    """st.secrets, then environment (or ``source`` when given, for tests)."""
    if source is not None:
        value = source.get(key)
    else:
        value = _secrets_lookup(key)
        if value is None:
            value = os.environ.get(key)
    if value is None:
        return default
    value = str(value).strip()
    return value if value != "" else default


def _int(key, default, source):
    raw = get(key, None, source)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_env: str = "local"
    supabase_url: str | None = None
    supabase_anon_key: str | None = field(default=None, repr=False)
    supabase_service_role_key: str | None = field(default=None, repr=False)
    database_url: str | None = field(default=None, repr=False)
    storage_bucket: str | None = None
    groq_api_key: str | None = field(default=None, repr=False)
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str | None = None
    llm_daily_request_budget: int = 80
    llm_per_user_daily: int = 10
    llm_rpm: int = 8
    admin_emails: tuple[str, ...] = ()
    privacy_notice_version: str | None = None
    telemetry_retention_days: int = 365
    max_upload_mb: int = 10
    session_idle_minutes: int = 60
    dev_auth_bypass: bool = False
    invalid_values: tuple[str, ...] = ()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_local(self) -> bool:
        return self.app_env == "local"

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return LOCAL_DATABASE_URL if self.is_local else ""

    @property
    def llm_enabled(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def dev_bypass_active(self) -> bool:
        return self.dev_auth_bypass and self.is_local


def load_settings(source: Mapping[str, str] | None = None) -> Settings:
    invalid = []
    app_env = (get("APP_ENV", "local", source) or "local").lower()
    if app_env not in APP_ENVS:
        invalid.append(f"APP_ENV must be one of {', '.join(APP_ENVS)}")
    admins = get("ADMIN_EMAILS", "", source) or ""
    return Settings(
        app_env=app_env,
        supabase_url=get("SUPABASE_URL", None, source),
        supabase_anon_key=get("SUPABASE_ANON_KEY", None, source),
        supabase_service_role_key=get("SUPABASE_SERVICE_ROLE_KEY", None, source),
        database_url=get("DATABASE_URL", None, source),
        storage_bucket=get("SUPABASE_STORAGE_BUCKET", None, source),
        groq_api_key=get("GROQ_API_KEY", None, source),
        groq_model=get("GROQ_MODEL", "openai/gpt-oss-120b", source),
        groq_fallback_model=get("GROQ_FALLBACK_MODEL", None, source),
        llm_daily_request_budget=_int("LLM_DAILY_REQUEST_BUDGET", 80, source),
        llm_per_user_daily=_int("LLM_PER_USER_DAILY", 10, source),
        llm_rpm=_int("LLM_RPM", 8, source),
        admin_emails=tuple(sorted({a.strip().lower() for a in admins.split(",") if a.strip()})),
        privacy_notice_version=get("PRIVACY_NOTICE_VERSION", None, source),
        telemetry_retention_days=_int("TELEMETRY_RETENTION_DAYS", 365, source),
        max_upload_mb=_int("MAX_UPLOAD_MB", 10, source),
        session_idle_minutes=_int("SESSION_IDLE_MINUTES", 60, source),
        dev_auth_bypass=(get("DEV_AUTH_BYPASS", "", source) or "").lower() in _TRUE,
        invalid_values=tuple(invalid),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


def reset_settings() -> None:
    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# Startup self-check
# ---------------------------------------------------------------------------
def _jwt_role(token: str | None):
    """The unverified ``role`` claim of a Supabase JWT key, or None."""
    if not token or token.count(".") != 2:
        return None
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(payload)).get("role")
    except (binascii.Error, ValueError, AttributeError):
        return None


def browser_key_is_privileged(settings: Settings) -> bool:
    """True if the key used for the client-facing auth flow is the service-role key."""
    anon = settings.supabase_anon_key
    if not anon:
        return False
    if settings.supabase_service_role_key and anon == settings.supabase_service_role_key:
        return True
    if anon.startswith("sb_secret_"):
        return True
    return _jwt_role(anon) == "service_role"


def self_check(settings: Settings) -> list[str]:
    """Return blocking configuration errors (names only, never values)."""
    errors = list(settings.invalid_values)
    if settings.dev_auth_bypass and not settings.is_local:
        errors.append("DEV_AUTH_BYPASS is set; it is allowed only when APP_ENV=local.")
    if not settings.is_production:
        return errors
    raw = {
        "SUPABASE_URL": settings.supabase_url,
        "SUPABASE_ANON_KEY": settings.supabase_anon_key,
        "SUPABASE_SERVICE_ROLE_KEY": settings.supabase_service_role_key,
        "DATABASE_URL": settings.database_url,
        "SUPABASE_STORAGE_BUCKET": settings.storage_bucket,
        "ADMIN_EMAILS": ",".join(settings.admin_emails),
        "PRIVACY_NOTICE_VERSION": settings.privacy_notice_version,
    }
    for key in REQUIRED_IN_PRODUCTION:
        if not raw.get(key):
            errors.append(f"Required secret {key} is missing.")
    if settings.database_url and settings.database_url.lower().startswith("sqlite"):
        errors.append("DATABASE_URL points to SQLite; production needs the Supabase pooler URI.")
    if browser_key_is_privileged(settings):
        errors.append("SUPABASE_ANON_KEY is a service-role/secret key; it must be the anon "
                      "(publishable) key.")
    return errors
