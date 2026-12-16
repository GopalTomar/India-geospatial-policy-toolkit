"""
State Geospatial Policy Toolkit — application shell.

Signed-in State/UT representatives answer the questionnaire with evidence; the toolkit
turns confirmed, evidence-backed answers into a six-deliverable policy package.
"""
import logging
import secrets

import streamlit as st

import bootstrap
import config
from core import logsafe, toolkit
from pages_modules import admin as admin_page
from pages_modules import assessment as assessment_page
from pages_modules import (
    best_practices,
    copilot,
    home,
    india_map,
    my_assessments,
    state_explorer,
)
from pages_modules import gaps as gaps_page
from pages_modules import glossary as glossary_page
from pages_modules import legal_register as legal_page
from pages_modules import registers as registers_page
from pages_modules import review as review_page
from pages_modules import review_confirm as confirm_page
from pages_modules import roadmap as roadmap_page
from services import authz
from ui import auth_gate, nav, privacy

st.set_page_config(page_title="State Geospatial Policy Toolkit",
                   page_icon="🛰️", layout="wide")

PAGES = {
    "home": home.render,
    "india_map": india_map.render,
    "state_explorer": state_explorer.render,
    "copilot": copilot.render,
    "best_practices": best_practices.render,
    "admin": admin_page.render,
    "assessment": assessment_page.render,
    "glossary": glossary_page.render,
    "gaps": gaps_page.render,
    "legal": legal_page.render,
    "roadmap": roadmap_page.render,
    "workflow": confirm_page.render,
    "review": review_page.render,
    "privacy": privacy.render_page,
    "assessments": my_assessments.render,
    "registers": registers_page.render,
}


@st.cache_resource(show_spinner="Initializing the toolkit...")
def _boot():
    return bootstrap.bootstrap()


def startup_gate():
    """Stop with an error screen if the deployment is misconfigured (names only)."""
    settings = config.get_settings()
    logsafe.install(settings)
    errors = config.self_check(settings)
    if errors:
        st.error("The toolkit cannot start because its configuration is incomplete or unsafe. "
                 "An administrator must fix the items below (see docs/DEPLOYMENT.md).")
        for e in errors:
            st.markdown(f"- {e}")
        st.stop()
    if settings.dev_bypass_active:
        st.markdown(
            "<div style='background:#B00020;color:#fff;padding:.5rem .8rem;border-radius:6px;"
            "font-weight:700'>LOCAL DEVELOPMENT MODE — sign-in bypass is ON. "
            "Never use this setting in production.</div>", unsafe_allow_html=True)
    return settings


def render_page(settings, page: str) -> None:
    """Run one page. In production an unexpected error shows a scrubbed message with a
    reference; the details go only to the (redacted) server log."""
    if settings.is_local:
        PAGES[page]()
        return
    try:
        PAGES[page]()
    except Exception:
        ref = secrets.token_hex(4)
        logging.getLogger(__name__).exception("Unhandled error on page %s (ref %s)", page, ref)
        st.error("Something went wrong on this page. Your saved work is safe. "
                 f"If it happens again, tell the administrator the reference {ref}.")


def main():
    toolkit.inject_theme()
    settings = startup_gate()
    report = _boot()
    if not report.get("schema_ok", True):
        st.error(report["warnings"][0])
        st.stop()
    actor = auth_gate.require_actor(settings)
    if actor is None:
        st.stop()
    st.session_state["_actor"] = actor

    # Resolve current page (programmatic nav sets _nav).
    if "_nav" in st.session_state:
        st.session_state["page"] = st.session_state.pop("_nav")
    page = st.session_state.setdefault("page", "home")
    if page not in PAGES:
        page = "home"

    if page == "admin" and not authz.allowed(actor, "users.manage"):
        page = "home"

    auth_gate.sidebar_account(actor)
    nav.render_sidebar(actor, page)
    st.sidebar.divider()
    toolkit.summary_panel()

    if report.get("warnings"):
        with st.sidebar.expander("⚠️ Build notes"):
            for w in report["warnings"]:
                st.write(w)
    st.sidebar.divider()
    if authz.allowed(actor, "library.manage") and \
            st.sidebar.button("Rebuild knowledge base", key="rebuild_kb"):
        bootstrap.bootstrap(force=True)
        _boot.clear()
        try:
            from core import rag
            rag.rebuild()
        except (OSError, ValueError, RuntimeError):
            logging.getLogger(__name__).warning("Knowledge base rebuild failed", exc_info=True)
        st.rerun()

    render_page(settings, page)
    st.caption(f"State Geospatial Policy Toolkit v{config.__version__}")


if __name__ == "__main__":
    main()
