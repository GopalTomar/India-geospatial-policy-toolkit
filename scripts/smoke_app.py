"""Smoke test of the Streamlit app: every page, for every role, with the local development
sign-in bypass on a throw-away SQLite database. Fictional Testland users only; no network,
no AI. Exits non-zero if any page raises.

    .venv\\Scripts\\python.exe scripts\\smoke_app.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ROLES = (("admin@example.org", "dev-admin", "analyst", "OTHER"),
         ("analyst@example.org", "dev-analyst", "analyst", "TL"),
         ("rep.tl@example.org", "dev-rep-tl", "state_representative", "TL"),
         ("reviewer.tl@example.org", "dev-reviewer-tl", "reviewer", "TL"),
         ("viewer.tl@example.org", "dev-viewer-tl", "viewer", "TL"))


def _setup(tmp: Path) -> int:
    os.environ.update(APP_ENV="local", DEV_AUTH_BYPASS="1", ADMIN_EMAILS="admin@example.org",
                      DATABASE_URL=f"sqlite:///{(tmp / 'smoke.db').as_posix()}")
    for k in [k for k in os.environ if k.startswith(("SUPABASE", "GROQ"))]:
        del os.environ[k]
    sys.path.insert(0, str(ROOT))
    os.chdir(ROOT)
    import config
    from core import database, storage
    from services import assessments as A
    from services import users
    database.init_engine()
    database.migrate()
    storage.set_store(storage.LocalStorage(tmp / "store"))
    settings = config.get_settings()

    def onboard(uid, email, role, state):
        form = users.OnboardingForm(f"Smoke {uid}", "Officer", "Testland Department (fictional)",
                                    None, state, "Training", None, role, True)
        return users.submit_onboarding(uid, email, form, settings)

    admin = users.actor_for(onboard("dev-admin", "admin@example.org", "analyst", "OTHER"))
    for email, uid, role, state in ROLES[1:]:
        onboard(uid, email, role, state)
        users.decide(admin, uid, True, scope_states=["TL"])

    def act(u):
        return users.actor_for(users.get_user(u))
    aid = A.create_assessment(act("dev-analyst"), "TL", "Smoke test (fictional)")
    A.save_answer(act("dev-rep-tl"), aid, "1.1", "answered", "No agency or cell exists")
    return aid


def _signed_in(email):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180).run()
    at.selectbox[0].set_value(email).run()
    at.button[0].click().run()            # sign in (development)
    at.button[0].click().run()            # confirm the session purpose
    return at


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        aid = _setup(Path(tmp))
        import app as appmod
        failures = []
        for email, *_ in ROLES:
            at = _signed_in(email)
            if not at.sidebar.button:
                failures.append(f"{email}: did not reach the app")
                continue
            for page in appmod.PAGES:
                at.session_state["assessment_id"] = aid
                at.session_state["_nav"] = page
                at.run()
                if at.exception:
                    failures.append(f"{email} {page}: {at.exception[0].value[:300]}")
            print(f"{email}: {len(appmod.PAGES)} pages checked")
        # stepper: Preview → Downloads stage on Review and confirm
        at = _signed_in("rep.tl@example.org")
        at.session_state["assessment_id"] = aid
        at.session_state["_nav"] = "assessments"
        at.run()
        next(b for b in at.sidebar.button if b.key == "nav_step_5").click().run()
        if at.session_state[f"stage_key_{aid}"] != "download" or at.exception:
            failures.append("stepper did not open the Downloads stage")
        for f in failures:
            print("FAIL", f)
        print("smoke: OK" if not failures else f"smoke: {len(failures)} failure(s)")
        return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
