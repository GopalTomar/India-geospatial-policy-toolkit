"""Shared fixtures. Tests never touch a real database or real credentials:
each session gets a fresh, migrated SQLite file in a temporary folder."""
import os

import pytest

# Isolate tests from any developer .env / secrets.
for _key in ("APP_ENV", "DATABASE_URL", "DEV_AUTH_BYPASS", "GROQ_API_KEY", "SUPABASE_URL",
             "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "ADMIN_EMAILS"):
    os.environ.pop(_key, None)
os.environ["APP_ENV"] = "local"

import config  # noqa: E402
from core import database  # noqa: E402

config.reset_settings()


@pytest.fixture(scope="session", autouse=True)
def _session_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    database.init_engine(f"sqlite:///{path.as_posix()}")
    database.migrate()
    yield
    database.engine().dispose()


@pytest.fixture()
def fresh_db(tmp_path):
    """A brand-new migrated database for tests that need isolation; restores the
    session database afterwards."""
    previous = database._URL
    database.init_engine(f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}")
    database.migrate()
    yield database.engine()
    database.init_engine(previous)
