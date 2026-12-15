"""
State Geospatial Policy Toolkit — application shell.

A practical, workflow-driven toolkit (not a dashboard) that guides a user from
state context → readiness diagnosis → gaps → planning → policy draft → compliance
→ benchmarking → a complete exported policy package.
"""
import streamlit as st

import bootstrap
import config
from core import toolkit
from ui import auth_gate, privacy
from pages_modules import admin as admin_page
from pages_modules import assessment as assessment_page
from pages_modules import glossary as glossary_page
from pages_modules import review as review_page
from services import authz
from pages_modules import (home, india_map, state_explorer, readiness,
                           policy_generator, copilot, comparison, entrepreneurship,
                           citizen_impact, legal_compliance, best_practices,
                           roadmap_generator, exporter, gap_analysis, workflow)

st.set_page_config(page_title="State Geospatial Policy Toolkit",
                   page_icon="🛰️", layout="wide")

PAGES = {
    "home": home.render,
    "workflow": workflow.render,
    "india_map": india_map.render,
    "state_explorer": state_explorer.render,
    "copilot": copilot.render,
    "readiness": readiness.render,
    "legal_compliance": legal_compliance.render,
    "gap_analysis": gap_analysis.render,
    "roadmap_generator": roadmap_generator.render,
    "best_practices": best_practices.render,
    "citizen_impact": citizen_impact.render,
    "entrepreneurship": entrepreneurship.render,
    "policy_generator": policy_generator.render,
    "comparison": comparison.render,
    "exporter": exporter.render,
    "admin": admin_page.render,
    "assessment": assessment_page.render,
    "glossary": glossary_page.render,
    "review": review_page.render,
    "privacy": privacy.render_page,
}


@st.cache_resource(show_spinner="Initializing the toolkit...")
def _boot():
    return bootstrap.bootstrap()


def startup_gate():
    """Stop with an error screen if the deployment is misconfigured (names only)."""
    settings = config.get_settings()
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
    if authz.allowed(actor, "users.manage"):
        if st.sidebar.button("Administration", key="nav_admin",
                             type="primary" if page == "admin" else "secondary"):
            toolkit.nav_to("admin")
    if authz.allowed(actor, "evidence.verify"):
        if st.sidebar.button("Review evidence", key="nav_review",
                             type="primary" if page == "review" else "secondary"):
            toolkit.nav_to("review")
    toolkit.sidebar_nav(page)
    if st.sidebar.button("Privacy notice", key="nav_privacy"):
        toolkit.nav_to("privacy")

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
        except Exception:
            pass
        st.rerun()

    PAGES[page]()
    st.caption(f"State Geospatial Policy Toolkit v{config.__version__}")


if __name__ == "__main__":
    main()