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


def _local_settings():
    return config.load_settings({"APP_ENV": "local", "ADMIN_EMAILS": "admin@example.org"})


@pytest.fixture
def people(fresh_db, tmp_path):
    """Fictional Testland users, one per role, all approved for TL (admin: adm)."""
    from core import storage
    from services import users
    storage.set_store(storage.LocalStorage(tmp_path / "store"))

    def onboard(uid, email, role, state):
        f = users.OnboardingForm("Person " + uid, "Officer", "Testland Dept", None, state,
                                 "Research", None, role, True)
        return users.submit_onboarding(uid, email, f, _local_settings())
    adm = users.actor_for(onboard("adm", "admin@example.org", "analyst", "OTHER"))
    for uid, email, role in (("ana", "analyst@example.org", "analyst"),
                             ("rep", "rep.tl@example.org", "state_representative"),
                             ("rep2", "rep2.tl@example.org", "state_representative"),
                             ("rev", "reviewer.tl@example.org", "reviewer"),
                             ("view", "viewer.tl@example.org", "viewer")):
        onboard(uid, email, role, "TL")
        users.decide(adm, uid, True, scope_states=["TL"])
    get = lambda uid: users.actor_for(users.get_user(uid))
    yield {k: get(k) for k in ("ana", "rep", "rep2", "rev", "view")} | {"adm": adm}
    storage.set_store(None)
