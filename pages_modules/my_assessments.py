"""My assessments: every assessment the user may open, with progress in words."""
import streamlit as st

from core import questionnaire as Q
from pages_modules.assessment import new_assessment_form
from services import assessments as A
from services import states
from services import workflow as W
from ui import components as C
from ui import context, nav
from ui.format import md


def _version_chip(pr):
    v = pr.latest
    if v is None:
        return "Not confirmed", "todo"
    if v.valid:
        return f"Version {v.version_no} confirmed (FINAL DRAFT)", "done"
    return f"Version {v.version_no} invalidated — re-confirm", "warn"


def render():
    actor = context.actor()
    st.title("My assessments")
    items = A.list_assessments(actor)
    new_assessment_form(actor, expanded=not items)
    if not items:
        C.empty_state("No assessments yet",
                      "An analyst creates an assessment for a State/UT; its State "
                      "representative then answers the questionnaire with evidence. "
                      "Assessments you may open will appear here.")
        return
    titles = Q.get().dimensions
    current = st.session_state.get("assessment_id")
    for a in items:
        pr = W.progress(actor, a["id"])
        name = states.state_name(a["state_code"]) or a["state_code"]
        with st.container(border=True):
            top = st.columns([4, 2])
            top[0].markdown(f"**#{a['id']} · {md(name)}**"
                            + (f" — {md(a['title'])}" if a["title"] else "")
                            + ("  _(open)_" if a["id"] == current else ""))
            label, kind = _version_chip(pr)
            C.chip(label, kind, top[1])
            st.caption(f"{C.meter_text(pr.meter)}. Gap decisions awaiting: "
                       f"{pr.awaiting_decisions}. Disputed answers: {pr.open_disputes}. "
                       f"Last changed {a['updated_at']:%d %b %Y}.")
            with st.expander("Evidence by dimension"):
                C.evidence_meter(pr.by_dimension, titles)
            b = st.columns(3)
            if b[0].button("Open questionnaire", key=f"open_{a['id']}", type="primary"):
                st.session_state["assessment_id"] = a["id"]
                nav.go("assessment")
            if b[1].button("Preview the draft", key=f"prev_{a['id']}"):
                st.session_state["assessment_id"] = a["id"]
                nav.go("workflow", "preview")
            if b[2].button("Downloads", key=f"dl_{a['id']}"):
                st.session_state["assessment_id"] = a["id"]
                nav.go("workflow", "download")
