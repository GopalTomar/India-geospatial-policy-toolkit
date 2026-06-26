"""Roadmap Generator tool: capacity tier -> Year 1/2/3/5 + KPIs, institutions, risks."""
import streamlit as st

from core import data_loader, db, toolkit
from services import roadmap as roadmap_svc

# Generic (non-fabricated) institution types and risks — enabling language only.
_RESPONSIBLE = {
    "Year 1": "State geospatial nodal cell; IT/e-governance department",
    "Year 2": "Nodal cell; line departments; state remote-sensing/SDI agency",
    "Year 3": "SDI agency; urban/local bodies; academia partners",
    "Year 5": "Whole-of-government; industry & start-up ecosystem",
}
_DEPENDENCIES = [
    "Sustained budget and political sponsorship",
    "Foundational base data availability and quality",
    "Inter-departmental data-sharing agreements",
    "Trained GIS personnel and retention",
]
_RISKS = [
    "Funding discontinuity between phases",
    "Data-quality and standards fragmentation",
    "Capacity gaps / staff attrition",
    "Privacy or security non-compliance",
]


def render():
    toolkit.tool_intro(
        "Roadmap Generator",
        "Produce a phased Year 1 / 2 / 3 / 5 implementation roadmap with KPIs, "
        "responsible institution types, dependencies and risks — based on the capacity "
        "tier (auto-used when an assessment exists).",
        "A readiness tier (from the assessment) or a manually chosen starting tier.",
        "A 3-year and 5-year roadmap with KPIs, institutions, dependencies and risks.",
        step="roadmap")

    name = toolkit.require_state()
    if not name:
        return
    code = data_loader.get_state(name)["state_code"]

    assessment = db.latest_assessment(code)
    if assessment:
        tier = assessment["tier"]
        st.info(f"Using assessed tier for {name}: **{tier}** "
                f"({assessment['composite_score']}/100).")
    else:
        tier = st.selectbox("No assessment on file — choose a starting tier",
                            ["Emerging", "Developing", "Advanced"])
        st.caption("Run the Readiness Assessment to derive this automatically.")

    if st.button("Generate roadmap", type="primary"):
        comp = st.session_state.get("last_compliance")
        comp = comp if (comp or {}).get("state") == name else None
        rm = roadmap_svc.build_roadmap(tier, assessment, comp)
        rm["state"] = name
        st.session_state["last_roadmap"] = rm
        st.rerun()

    rm = st.session_state.get("last_roadmap")
    if rm and rm.get("state") == name:
        if rm.get("priority_actions"):
            st.caption("Year 1 leads with the foundational priorities drawn from your gap "
                       "analysis (marked “Foundational”), ahead of the phased ambitions.")
        for horizon, items in rm["horizons"].items():
            with st.container(border=True):
                st.markdown(f"### {horizon}")
                for it in items:
                    st.markdown(f"- {it}")
                st.caption(f"Responsible (institution types): {_RESPONSIBLE.get(horizon, '—')}")
        st.subheader("Key Performance Indicators")
        for k in rm["kpis"]:
            st.markdown(f"- {k}")
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Dependencies")
            for d in _DEPENDENCIES:
                st.markdown(f"- {d}")
        with c2:
            st.subheader("Risks")
            for r in _RISKS:
                st.markdown(f"- {r}")

        st.divider()
        toolkit.next_action(
            f"Generate a draft State Geospatial Policy for {name} using this roadmap.",
            "policy_generator", "Go to Policy Drafting Tool")