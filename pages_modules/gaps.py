"""Gaps and selection: the State decides which identified gaps this policy addresses."""
from __future__ import annotations

import html

import streamlit as st

from core import questionnaire as Q
from services import authz, states
from services import data_requests as DR
from services import gaps as G
from ui import context

SEVERITY = {"high": "High (binding obligation)", "medium": "Medium", "low": "Low"}
STATUS = {"identified": "Identified (documented)", "reported_absence": "Reported absence "
          "(self-declared)"}


def _gap_header(g: G.GapResult, q) -> str:
    row = f" — {html.escape(g.row_label)}" if g.row_label else ""
    return (f"**{g.code}** {html.escape(g.title)}{row}  \n"
            f"Question {g.item_id}: {html.escape(q.items[g.item_id].text)}")


def _decide(actor, aid, g: G.GapResult, can_select: bool):
    with st.container(border=True):
        st.markdown(_gap_header(g, Q.get()))
        st.caption(f"{STATUS[g.status]} · Severity: {SEVERITY[g.severity]}"
                   + (f" · {g.detail}" if g.detail else ""))
        st.markdown(f"*Implications:* {html.escape(g.implications)}")
        st.markdown("*Proposed intervention:* policy clause "
                    f"{', '.join(g.clauses)}; roadmap action {', '.join(g.actions)}"
                    + (f"; linked requirements {', '.join(g.requirement_ids)}"
                       if g.requirement_ids else ""))
        if g.binding:
            st.warning(f"Linked to a binding obligation. {G.LEGAL_REVIEW_NOTE}")
        key = f"gap_{aid}_{g.code}"
        current = {None: None, True: 0, False: 1}[g.selected]
        choice = st.radio(G.SELECTION_PROMPT, ["Yes — address it", "No — do not address it"],
                          index=current, key=key, horizontal=True, disabled=not can_select)
        note = st.text_input("Note (optional)", value=g.selection_note or "",
                             key=f"{key}_note", disabled=not can_select)
        if can_select and choice is not None:
            want = choice.startswith("Yes")
            if want != g.selected or (note or None) != g.selection_note:
                if st.button("Save decision", key=f"{key}_save", type="primary"):
                    try:
                        G.select_gap(actor, aid, g.code, g.row_key, want, note)
                        st.rerun()
                    except (ValueError, authz.PermissionDenied) as exc:
                        st.error(str(exc))
        st.caption(f"Decision: {G.selection_label(g)}")


def render():
    from pages_modules.assessment import _pick_assessment

    actor = context.actor()
    st.title("Gaps and selection")
    st.caption("A gap is recorded where an answer shows that a capability or arrangement is "
               "absent. Choosing whether to address it in this policy does not change any "
               "score. Gaps you do not select stay in the Assessment Report as 'Not selected'.")
    pick = _pick_assessment(actor)
    if not pick:
        return
    aid, state_code = pick["id"], pick["state_code"]
    can_select = authz.allowed(actor, "gap.select", state_code)
    rpt = G.report(actor, aid)
    q = Q.get()
    c = st.columns(4)
    c[0].metric("Awaiting decision", len(rpt.awaiting_decision))
    c[1].metric("Selected", len(rpt.selected))
    c[2].metric("Not selected", len(rpt.not_selected))
    c[3].metric("Data required", len(rpt.data_required))
    t1, t2, t3, t4 = st.tabs(["Decide", "For legal review", "Data required", "All gaps"])
    with t1:
        todo = rpt.awaiting_decision + rpt.selected + rpt.not_selected
        if not todo:
            st.info("No gaps identified from the answers so far.")
        for g in sorted(todo, key=lambda g: (g.selected is not None, q.order.index(g.item_id))):
            _decide(actor, aid, g, can_select)
    with t2:
        st.caption(G.LEGAL_REVIEW_NOTE)
        if not rpt.for_legal_review:
            st.info("No gap is linked to a binding obligation.")
        for g in rpt.for_legal_review:
            st.markdown(f"- {_gap_header(g, q)} — requirements "
                        f"{', '.join(g.requirement_ids)} · decision: {G.selection_label(g)}")
    with t3:
        reqs = DR.sync(actor, aid)
        if not reqs:
            st.info("Nothing outstanding.")
        else:
            st.dataframe([{"Question": r.item_id + (f" · {r.row_label}" if r.row_label else ""),
                           "Reason": r.reason, "Department": r.department,
                           "Official source to consult": r.official_source} for r in reqs],
                         hide_index=True, width="stretch")
    with t4:
        st.dataframe([{"Gap": g.code, "Title": g.title, "Row": g.row_label or "",
                       "Status": g.status.replace("_", " "), "Severity": g.severity or "",
                       "Binding": "Yes" if g.binding else "No",
                       "Decision": G.selection_label(g)} for g in rpt.gaps],
                     hide_index=True, width="stretch")
    st.caption(f"Gap rules {G.rules().version} ({G.rules().status}). State/UT: "
               f"{states.state_name(state_code) or state_code}.")
