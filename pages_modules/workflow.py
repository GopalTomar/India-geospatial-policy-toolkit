"""Guided Toolkit Workflow — an 8-step wizard that threads the tools together."""
import streamlit as st

from core import toolkit, data_loader

_DESC = {
    "select": "Choose the State/UT you are building a policy for. This context is "
              "remembered across every tool.",
    "context": "Review the State/UT's geography, economy, hazards and framework-derived "
               "focus areas in the State Context Builder.",
    "readiness": "Complete the 24-question Readiness Assessment to get a capacity tier. "
                 "No score exists until you submit this.",
    "gaps": "Review the institutional, data, technology, capacity, legal and "
            "implementation gaps derived from your assessment.",
    "roadmap": "Generate a phased Year 1/2/3/5 implementation roadmap with KPIs.",
    "draft": "Generate a structured draft State Geospatial Policy.",
    "compliance": "Check the draft/state against the framework's legal components.",
    "export": "Export the complete policy toolkit package (Markdown / DOCX / PDF).",
}


def render():
    st.title("Guided Toolkit Workflow")
    cur = toolkit.current_step()
    toolkit.progress(toolkit.STEP_KEYS[cur])

    # Step 1 is special: pick the state right here.
    if not toolkit.active_state():
        st.markdown("<div class='tk-intro'><b>Step 1 of 8 · Select State/UT</b><br>"
                    "Pick the State/UT to begin.</div>", unsafe_allow_html=True)
        pick = st.selectbox("State/UT", data_loader.state_names())
        if st.button("Start with this State/UT", type="primary"):
            toolkit.set_active_state(pick)
            st.rerun()
        return

    st.markdown(f"<div class='tk-intro'><b>Working State/UT:</b> "
                f"{toolkit.active_state()}</div>", unsafe_allow_html=True)

    # Step checklist with status + jump buttons.
    for i, key in enumerate(toolkit.STEP_KEYS):
        done = toolkit.is_done(key)
        label = toolkit.STEP_LABELS[key]
        with st.container(border=True):
            cols = st.columns([0.6, 4, 1.4])
            cols[0].markdown("✅" if done else ("🟠" if i == cur else "⬜"))
            cols[1].markdown(f"**Step {i + 1}: {label}**  \n{_DESC[key]}")
            page = toolkit.STEP_PAGE[key]
            if key == "select":
                with cols[2]:
                    if st.button("Change State/UT", key=f"wf_{key}"):
                        toolkit.nav_to("india_map")
            else:
                with cols[2]:
                    btn = "Open tool" if not done else "Review"
                    if st.button(btn, key=f"wf_{key}",
                                 type="primary" if i == cur else "secondary"):
                        toolkit.nav_to(page)

    st.divider()
    if toolkit.current_step() == len(toolkit.STEPS) - 1 and toolkit.is_done("export"):
        st.success("Workflow complete — your policy toolkit package has been exported.")
    else:
        nxt = toolkit.STEP_KEYS[toolkit.current_step()]
        st.info(f"You are on step {toolkit.current_step() + 1} of {len(toolkit.STEPS)}: "
                f"**{toolkit.STEP_LABELS[nxt]}**.")
