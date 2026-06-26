"""
State Geospatial Policy Toolkit — application shell.

A practical, workflow-driven toolkit (not a dashboard) that guides a user from
state context → readiness diagnosis → gaps → planning → policy draft → compliance
→ benchmarking → a complete exported policy package.
"""
import streamlit as st

import bootstrap
from core import toolkit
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
}


@st.cache_resource(show_spinner="Initializing the toolkit...")
def _boot():
    return bootstrap.bootstrap()


def main():
    toolkit.inject_theme()
    report = _boot()

    # Resolve current page (programmatic nav sets _nav).
    if "_nav" in st.session_state:
        st.session_state["page"] = st.session_state.pop("_nav")
    page = st.session_state.setdefault("page", "home")
    if page not in PAGES:
        page = "home"

    toolkit.sidebar_nav(page)
    if hasattr(toolkit, "ai_settings_panel"):
        toolkit.ai_settings_panel()

    if report.get("warnings"):
        with st.sidebar.expander("⚠️ Build notes"):
            for w in report["warnings"]:
                st.write(w)
    st.sidebar.divider()
    if st.sidebar.button("Rebuild knowledge base", key="rebuild_kb"):
        bootstrap.bootstrap(force=True)
        _boot.clear()
        try:
            from core import rag
            rag.rebuild()
        except Exception:
            pass
        st.rerun()

    PAGES[page]()


if __name__ == "__main__":
    main()