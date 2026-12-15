"""Shared fixtures. Tests never touch a real database or real credentials:
each session gets a fresh, migrated SQLite file in a temporary folder."""
import os
import shutil

import pytest

# Isolate tests from any developer .env / secrets.
for _key in ("APP_ENV", "DATABASE_URL", "DEV_AUTH_BYPASS", "GROQ_API_KEY", "SUPABASE_URL",
             "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "ADMIN_EMAILS"):
    os.environ.pop(_key, None)
os.environ["APP_ENV"] = "local"

import config  # noqa: E402
from core import database  # noqa: E402

config.reset_settings()


_TEMPLATE = {}


@pytest.fixture(scope="session", autouse=True)
def _session_db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("db")
    template = folder / "template.db"
    database.init_engine(f"sqlite:///{template.as_posix()}")
    database.migrate()
    database.engine().dispose()
    _TEMPLATE["path"] = template
    path = folder / "test.db"
    shutil.copyfile(template, path)
    database.init_engine(f"sqlite:///{path.as_posix()}")
    yield
    database.engine().dispose()


@pytest.fixture()
def fresh_db(tmp_path):
    """A brand-new migrated database (a copy of the session's migrated template) for
    tests that need isolation; restores the session database afterwards."""
    previous = database._URL
    path = tmp_path / "fresh.db"
    shutil.copyfile(_TEMPLATE["path"], path)
    database.init_engine(f"sqlite:///{path.as_posix()}")
    yield database.engine()
    database.engine().dispose()
    database.init_engine(previous)
