"""Citizen Impact Planner — prioritise location-based citizen services for a State/UT."""
import streamlit as st

from core import data_loader, framework_content, toolkit
from services import recommendations


def render():
    toolkit.tool_intro(
        "Citizen Impact Planner",
        "Prioritise citizen-facing geospatial services for a State/UT, tailored to its "
        "geography, so the policy delivers visible public value.",
        "A selected State/UT.",
        "Framework citizen use cases + a prioritised shortlist for your State/UT.")

    name = toolkit.require_state()
    if not name:
        return

    st.subheader("Framework citizen use cases")
    for cname, desc in framework_content.CITIZEN_USE_CASES:
        st.markdown(f"**{cname}** — {desc}")

    st.divider()
    rec = recommendations.for_state(name)
    st.subheader(f"Prioritised for {name}")
    if rec and rec["citizen_use_cases"]:
        for u in rec["citizen_use_cases"]:
            st.markdown(f"- {u}")
        st.caption(f"Prioritised by geography type: {rec['geography_type']}.")
    else:
        st.write("Data not available")

    st.divider()
    toolkit.next_action("Fold these services into the draft policy.",
                        "policy_generator", "Go to Policy Drafting Tool")
