"""WS-A: configuration loading and the production self-check."""
import base64
import json
import re
from pathlib import Path

import pytest

import config

ROOT = Path(__file__).resolve().parents[1]


def _jwt(role):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{b64({'alg': 'HS256'})}.{b64({'role': role})}.signature"


def _prod(**over):
    base = {
        "APP_ENV": "production",
        "SUPABASE_URL": "https://project.example.org",
        "SUPABASE_ANON_KEY": _jwt("anon"),
        "SUPABASE_SERVICE_ROLE_KEY": _jwt("service_role"),
        "DATABASE_URL": "postgresql+psycopg://user:pw@pooler.example.org:6543/postgres",
        "SUPABASE_STORAGE_BUCKET": "evidence",
        "ADMIN_EMAILS": "admin@example.org",
        "PRIVACY_NOTICE_VERSION": "2026-12-draft",
    }
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def test_defaults_local():
    s = config.load_settings({})
    assert s.app_env == "local"
    assert s.groq_model == "openai/gpt-oss-120b"
    assert s.groq_fallback_model is None
    assert (s.llm_daily_request_budget, s.llm_per_user_daily, s.llm_rpm) == (80, 10, 8)
    assert (s.telemetry_retention_days, s.max_upload_mb, s.session_idle_minutes) == (365, 10, 60)
    assert s.effective_database_url.startswith("sqlite:///")
    assert config.self_check(s) == []
    assert not s.llm_enabled


def test_no_llama_defaults_anywhere():
    text = (ROOT / "config.py").read_text(encoding="utf-8") + \
        (ROOT / "services" / "llm.py").read_text(encoding="utf-8")
    assert "llama" not in text.lower()
    assert "ALLOW_SERVER_API_KEY" not in text


def test_valid_production_passes():
    assert config.self_check(config.load_settings(_prod())) == []


@pytest.mark.parametrize("missing", config.REQUIRED_IN_PRODUCTION)
def test_missing_required_secret_blocks(missing):
    errors = config.self_check(config.load_settings(_prod(**{missing: None})))
    assert any(missing in e for e in errors)


def test_sqlite_blocked_in_production():
    errors = config.self_check(config.load_settings(_prod(DATABASE_URL="sqlite:///x.db")))
    assert any("SQLite" in e for e in errors)


def test_dev_bypass_blocked_outside_local():
    errors = config.self_check(config.load_settings(_prod(DEV_AUTH_BYPASS="true")))
    assert any("DEV_AUTH_BYPASS" in e for e in errors)
    local = config.load_settings({"APP_ENV": "local", "DEV_AUTH_BYPASS": "1"})
    assert local.dev_bypass_active and config.self_check(local) == []


@pytest.mark.parametrize("anon", [_jwt("service_role"), "sb_secret_abc123", "SAME"])
def test_service_role_key_as_browser_key_blocked(anon):
    over = {"SUPABASE_ANON_KEY": anon}
    if anon == "SAME":
        over = {"SUPABASE_ANON_KEY": "sb_publishable_x", "SUPABASE_SERVICE_ROLE_KEY": "sb_publishable_x"}
    errors = config.self_check(config.load_settings(_prod(**over)))
    assert any("service-role" in e for e in errors)


def test_invalid_app_env():
    errors = config.self_check(config.load_settings({"APP_ENV": "staging"}))
    assert any("APP_ENV" in e for e in errors)


def test_errors_never_contain_values():
    secret = "postgresql://user:VERYSECRET@host/db"
    s = config.load_settings(_prod(SUPABASE_URL=None, DATABASE_URL=secret))
    assert "VERYSECRET" not in " ".join(config.self_check(s))
    assert "VERYSECRET" not in repr(s)


def test_admin_emails_normalised():
    s = config.load_settings({"ADMIN_EMAILS": " A@Example.org, b@example.org ,"})
    assert s.admin_emails == ("a@example.org", "b@example.org")


@pytest.mark.parametrize("path", [".env.example", ".streamlit/secrets.toml.example"])
def test_example_files_list_every_key_without_values(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    keys = config.ALL_KEYS if path == ".env.example" else \
        [k for k in config.ALL_KEYS if k != "DEV_AUTH_BYPASS"]
    for key in keys:
        assert re.search(rf"^{key}\s*=", text, re.M), key
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if key.strip() != "APP_ENV":
                assert value.strip() in ("", '""'), f"{key} has a value"


def test_gitignore_covers_secret_and_data_paths():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for entry in [".env", ".streamlit/secrets.toml", "*.db", "uploads/", "storage/",
                  "backups/", ".venv/", "__pycache__/", ".coverage"]:
        assert entry in text, entry
