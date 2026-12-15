"""Sidebar navigation: Home · My assessments · the five-step stepper · reference pages.

The stepper's status for each step is worked out by `stepper()` (pure, tested) and shown in
words in the button label, so it never depends on colour.
"""
from __future__ import annotations

from dataclasses import dataclass

import streamlit as st

from services import authz


@dataclass
class Step:
    number: int
    title: str
    page: str
    stage: str | None      # review-and-confirm stage, when the step lives on that page
    status: str            # words, e.g. "12 of 37 answered"
    kind: str              # done | progress | todo | warn

    @property
    def label(self) -> str:
        mark = {"done": "✓", "progress": "◐", "todo": "○", "warn": "!"}[self.kind]
        return f"{mark} {self.number}. {self.title} — {self.status}"


def stepper(pr) -> list[Step]:
    """Status of the five steps for one assessment (pr: workflow.Progress, or None)."""
    if pr is None:
        none = "choose an assessment"
        return [Step(1, "Assess", "assessment", None, none, "todo"),
                Step(2, "Gaps and selection", "gaps", None, none, "todo"),
                Step(3, "Preview", "workflow", "preview", none, "todo"),
                Step(4, "Confirm", "workflow", "confirm", none, "todo"),
                Step(5, "Downloads", "workflow", "download", none, "todo")]
    m = pr.meter
    if m.asked and m.answered >= m.asked:
        assess = ("all answered", "done")
    elif m.answered:
        assess = (f"{m.answered} of {m.asked} answered", "progress")
    else:
        assess = ("not started", "todo")
    if pr.open_disputes:
        assess = (f"{pr.open_disputes} disputed", "warn")
    gaps = (f"{pr.awaiting_decisions} to decide", "progress") if pr.awaiting_decisions \
        else (("decided", "done") if m.answered else ("not started", "todo"))
    preview = ("available", "progress") if m.answered else ("after answers", "todo")
    v = pr.latest
    if v is not None and v.valid:
        confirm = (f"version {v.version_no} confirmed", "done")
        downloads = ("ready", "done")
    elif v is not None:
        confirm = ("confirmation invalidated", "warn")
        downloads = ("preview only", "progress")
    else:
        confirm = ("not confirmed", "todo")
        downloads = ("preview only", "progress") if m.answered else ("after answers", "todo")
    return [Step(1, "Assess", "assessment", None, *assess),
            Step(2, "Gaps and selection", "gaps", None, *gaps),
            Step(3, "Preview", "workflow", "preview", *preview),
            Step(4, "Confirm", "workflow", "confirm", *confirm),
            Step(5, "Downloads", "workflow", "download", *downloads)]


def reference_items(actor) -> list[tuple[str, str]]:
    """(label, page) for the pages below the stepper, filtered by role."""
    items = [("Legal register", "legal"), ("Implementation roadmap", "roadmap"),
             ("Registers", "registers")]
    if authz.allowed(actor, "evidence.verify"):
        items.append(("Evidence queue", "review"))
    items += [("Policy Copilot", "copilot"), ("State context", "state_explorer"),
              ("India map", "india_map"), ("Best practices", "best_practices"),
              ("Glossary", "glossary"), ("Privacy notice", "privacy")]
    if authz.allowed(actor, "users.manage"):
        items.append(("Administration", "admin"))
    return items


def go(page: str, stage: str | None = None) -> None:
    if stage:
        st.session_state["workflow_stage"] = stage
    st.session_state["_nav"] = page
    st.rerun()


def _button(label, key, active, page, stage=None):
    clicked = st.sidebar.button(label, key=key, type="primary" if active else "secondary")
    if clicked and not active:
        go(page, stage)


def render_sidebar(actor, page: str) -> None:
    from services import workflow as W
    st.sidebar.markdown("### State Geospatial Policy Toolkit")
    _button("Home", "nav_home", page == "home", "home")
    _button("My assessments", "nav_assessments", page == "assessments", "assessments")
    aid = st.session_state.get("assessment_id")
    pr = None
    if aid:
        try:
            pr = W.progress(actor, aid)
        except (authz.PermissionDenied, W.WorkflowError, ValueError):
            pr = None
    st.sidebar.markdown('<div class="tk-section">Policy package</div>',
                        unsafe_allow_html=True)
    if aid and pr is not None:
        st.sidebar.caption(f"Assessment #{int(aid)}")
    current_stage = st.session_state.get(f"stage_key_{aid}") if aid else None
    for s in stepper(pr):
        active = page == s.page and (s.stage is None or s.stage == current_stage)
        _button(s.label, f"nav_step_{s.number}", active, s.page, s.stage)
    st.sidebar.markdown('<div class="tk-section">Reference and review</div>',
                        unsafe_allow_html=True)
    for label, key in reference_items(actor):
        _button(label, f"nav_{key}", page == key, key)
