"""Entrepreneurship Opportunity Explorer — state-tailored geospatial venture ideas."""
import streamlit as st

from core import data_loader, framework_content, toolkit
from services import recommendations


def render():
    toolkit.tool_intro(
        "Entrepreneurship Opportunity Explorer",
        "Surface geospatial enterprise and start-up opportunities for a State/UT, to "
        "support the framework's enterprise-enablement objective.",
        "A selected State/UT.",
        "Framework enterprise components + state-tailored opportunity ideas.")

    st.subheader("Framework enterprise components")
    for cname, desc in framework_content.ENTREPRENEURSHIP_COMPONENTS:
        st.markdown(f"**{cname}** — {desc}")

    st.divider()
    name = toolkit.require_state()
    if not name:
        return
    rec = recommendations.for_state(name)
    st.subheader(f"Opportunities for {name}")
    if rec and rec["entrepreneurship"]:
        for o in rec["entrepreneurship"]:
            st.markdown(f"- {o}")
        st.caption(f"Derived from geography: {rec['geography_type']} · "
                   f"economy: {rec['economy_type']}.")
    else:
        st.write("Data not available")

    st.divider()
    toolkit.next_action("Reflect these in the draft policy's enterprise section.",
                        "policy_generator", "Go to Policy Drafting Tool")
