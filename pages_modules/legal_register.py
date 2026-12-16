"""Legal and Regulatory Alignment Register: requirement-level matrix, reviewer-confirmed."""
from __future__ import annotations

import streamlit as st

from services import authz
from services import legal_register as L
from ui import context


def _source_line(r: L.RegisterRow) -> str:
    s = r.source
    issued = f", {s.issuer}" if s.issuer else ""
    dated = f", {s.date}" if s.date else ""
    clause = r.requirement.clause_ref or "clause reference not yet read from the primary text"
    return f"{s.title}{issued}{dated} — {clause} — [source]({s.url}) (checked {s.checked_on:%d %b %Y})"


def _review_form(actor, aid: int, r: L.RegisterRow):
    rid = r.requirement.id
    choices = [r.proposal.status] + [s for s in ("Aligned", "Partially aligned", "Conflicting",
                                                 "Not applicable") if s != r.proposal.status]
    with st.form(f"legal_{aid}_{rid}"):
        status = st.selectbox("Status", choices, key=f"legal_{aid}_{rid}_status",
                              help="The first option is the engine's proposal. Not addressed "
                                   "and Insufficient evidence are set by the engine only.")
        reason = st.text_area("Reason (required to change the proposal or for Not applicable)",
                              value=r.reason or "", key=f"legal_{aid}_{rid}_reason")
        qs = st.text_area("Quoted State text", value=r.quoted_state_text or "",
                          key=f"legal_{aid}_{rid}_qs")
        qn = st.text_area("Quoted national text (required for Conflicting)",
                          value=r.quoted_national_text or "", key=f"legal_{aid}_{rid}_qn")
        if st.form_submit_button("Confirm status", type="primary"):
            try:
                L.set_status(actor, aid, rid, status, reason=reason, quoted_state_text=qs,
                             quoted_national_text=qn)
                st.rerun()
            except (ValueError, authz.PermissionDenied) as exc:
                st.error(str(exc))


def render():
    from pages_modules.assessment import _pick_assessment

    actor = context.actor()
    st.title("Legal and regulatory alignment register")
    st.warning(L.DISCLAIMER)
    pick = _pick_assessment(actor)
    if not pick:
        return
    aid = pick["id"]
    reg = L.register(actor, aid)
    can_set = authz.allowed(actor, "legal.set_status", pick["state_code"])
    if reg.stale_sources:
        st.error("Some cited sources were last checked more than 180 days ago: "
                 + ", ".join(s.id for s in reg.stale_sources) + ". Re-check them before export.")
    st.caption("Counts by status (statuses are not added into a score).")
    st.dataframe([{"Status": k, "Requirements": v} for k, v in reg.counts.items()],
                 hide_index=True, width="stretch")
    t1, t2, t3 = st.tabs(["Requirements", "Unresolved", "For legal review"])
    with t1:
        for r in reg.rows:
            label = r.display_status + ("" if r.confirmed else " (proposed, not yet confirmed)")
            with st.expander(f"{r.requirement.id} · {label} · {r.requirement.text}"):
                if r.requirement.binding:
                    st.markdown("**Binding obligation.**")
                st.markdown(_source_line(r))
                st.markdown(f"*Tested by:* {', '.join(r.requirement.tested_by)}")
                st.markdown(f"*Engine proposal:* {r.proposal.status} — {r.proposal.reason}")
                for f in r.proposal.findings:
                    st.caption(f"Question {f.item_id}: {f.note}")
                if r.quoted_state_text:
                    st.markdown(f"*State text:* {r.quoted_state_text}")
                if r.quoted_national_text:
                    st.markdown(f"*National text:* {r.quoted_national_text}")
                if r.stale_confirmation:
                    st.info("The answers changed since this row was confirmed; it needs "
                            "review again.")
                if r.confirmed:
                    st.caption(f"Confirmed by a reviewer on {r.confirmed_at:%d %b %Y}."
                               + (f" Reason: {r.reason}" if r.reason else ""))
                if can_set:
                    _review_form(actor, aid, r)
    with t2:
        if not reg.unresolved:
            st.info("Every row is confirmed and none is Conflicting or Insufficient evidence.")
        for r in reg.unresolved:
            st.markdown(f"- **{r.requirement.id}** {r.display_status}"
                        f"{'' if r.confirmed else ' (not yet confirmed)'} — {r.proposal.reason}")
    with t3:
        if not reg.for_legal_review:
            st.info("Nothing for legal review.")
        for r in reg.for_legal_review:
            st.markdown(f"- **{r.requirement.id}** {r.requirement.text} — {r.display_status}")
    st.caption(L.DISCLAIMER)
