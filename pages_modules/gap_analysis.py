"""Gap Analysis Summary tool: institutional/data/tech/capacity/legal/implementation."""
import streamlit as st

from core import toolkit
from services import gap_analysis


def render():
    toolkit.tool_intro(
        "Gap Analysis Summary",
        "Synthesise gaps across institutional, data, technology, capacity, legal and "
        "implementation areas — derived entirely from your own readiness answers, your "
        "compliance check, and factual missing-data flags. Nothing is invented.",
        "A completed Readiness Assessment (and, optionally, a Legal Compliance check).",
        "A categorised gap summary and a recommended planning next step.",
        step="gaps")

    name = toolkit.require_state()
    if not name:
        return

    compliance = None
    lc = st.session_state.get("last_compliance")
    if lc and lc.get("state") == name:
        compliance = lc
        st.caption("Including your latest Legal Compliance result for this State/UT.")

    result = gap_analysis.analyze(name, compliance)
    if not result.get("available"):
        st.warning(result.get("reason"))
        if st.button("Go to Readiness Assessment", type="primary"):
            toolkit.nav_to("readiness")
        return

    st.markdown(f"<div class='tk-intro'>{result['summary']}</div>", unsafe_allow_html=True)

    any_gap = False
    for cat, items in result["categories"].items():
        with st.container(border=True):
            st.markdown(f"**{cat} gaps** — {len(items)} item(s)")
            if items:
                any_gap = True
                for it in items:
                    st.markdown(f"- {it}")
            else:
                st.caption("No gaps flagged from your inputs in this category.")

    data_to_source = result.get("data_to_source") or []
    if data_to_source:
        with st.container(border=True):
            st.markdown("**Official statistics still to be sourced** "
                        "— *not capability gaps; reference data not yet filled*")
            for d in data_to_source:
                st.markdown(f"- {d}")

    toolkit.mark_done("gaps", name)
    st.divider()
    if any_gap:
        toolkit.next_action(
            "Generate an implementation roadmap that targets these gaps by capacity tier.",
            "roadmap_generator", "Go to Roadmap Generator")
    else:
        toolkit.next_action(
            "No major gaps flagged — proceed to generate the roadmap and policy draft.",
            "roadmap_generator", "Go to Roadmap Generator")
