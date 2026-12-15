"""Reviewer workspace: verify or return evidence, resolve disputes, see what has expired."""
from __future__ import annotations

import html
from datetime import date, timedelta

import streamlit as st

from core import questionnaire as Q
from services import assessments as A
from services import authz, states
from services import evidence as E
from ui import context


def _fmt_value(v):
    if isinstance(v, list):
        return "; ".join(map(str, v))
    if isinstance(v, dict):
        return "; ".join(f"{k.replace('_', ' ')}: {x}" for k, x in v.items())
    return "—" if v is None else str(v)


def _queue(actor):
    q = E.review_queue(actor)
    if not q:
        st.info("Nothing is waiting for review.")
        return
    st.caption("Open the document or link, check that the excerpt supports the answer, then "
               "verify it or return it with a note. Verified Acts, Rules, Gazette "
               "notifications and Government Orders carry high confidence; other sources "
               "medium.")
    for e in q:
        with st.container(border=True):
            st.markdown(
                f"**{html.escape(states.state_name(e['state_code']) or e['state_code'])} · "
                f"assessment #{e['assessment_id']} · {e['item_id']}** "
                f"{html.escape(e['item_text'])}"
                f"{' · row ' + html.escape(e['row_key']) if e['row_key'] else ''}")
            st.markdown(f"{html.escape(e['evidence_type'])}"
                        f"{' — ' + html.escape(e['title']) if e['title'] else ''}"
                        f"{' · ' + html.escape(e['issuer']) if e['issuer'] else ''}"
                        f"{' · ' + e['date'].strftime('%d %b %Y') if e['date'] else ''}")
            if e["excerpt"]:
                st.caption(f"“{e['excerpt']}”"
                           + (f" ({e['page_clause']})" if e["page_clause"] else ""))
            if e["url"]:
                st.caption(e["url"])
            aset = A.answer_set(actor, e["assessment_id"])
            ans = (aset.rows.get(e["item_id"], {}).get(e["row_key"]) if e["row_key"]
                   else aset.answers.get(e["item_id"]))
            st.markdown(f"Answer: **{html.escape(_fmt_value(ans.value if ans else None))}**"
                        if ans and ans.state == "answered"
                        else f"Answer state: {ans.state if ans else 'not answered'}")
            if e["has_file"] and st.button("Open attached file", key=f"rv_open_{e['id']}"):
                f = E.open_file(actor, e["id"])
                if "url" in f:
                    st.link_button("Download (link valid for 2 minutes)", f["url"])
                else:
                    st.download_button("Download file", f["data"], file_name=f["name"],
                                       mime=f["mime"], key=f"rv_dl_{e['id']}")
            if e["own"]:
                st.warning("You submitted this evidence, so another reviewer must check it.")
                continue
            c1, c2 = st.columns(2)
            with c1:
                rb = st.date_input("Review again by", value=date.today() + timedelta(days=365),
                                   min_value=date.today() + timedelta(days=1),
                                   key=f"rv_rb_{e['id']}", format="DD/MM/YYYY")
                if st.button("Verify", key=f"rv_ok_{e['id']}", type="primary",
                             disabled=not (e["url"] or e["has_file"])):
                    try:
                        E.verify(actor, e["id"], rb)
                        st.rerun()
                    except (E.EvidenceError, authz.PermissionDenied) as exc:
                        st.error(str(exc))
                if not (e["url"] or e["has_file"]):
                    st.caption("Self-declared: nothing to open. Return it to ask for a "
                               "document, or leave it as self-declared.")
            with c2:
                note = st.text_area("Note to the State (required to return)",
                                    key=f"rv_note_{e['id']}", max_chars=1000)
                if st.button("Return with note", key=f"rv_ret_{e['id']}"):
                    try:
                        E.return_evidence(actor, e["id"], note)
                        st.rerun()
                    except (E.EvidenceError, authz.PermissionDenied) as exc:
                        st.error(str(exc))


def _assessment_picker(actor, key):
    items = [a for a in A.list_assessments(actor)]
    if not items:
        st.info("No assessments in your States/UTs.")
        return None
    return st.selectbox("Assessment", items, key=key,
                        format_func=lambda a: f"#{a['id']} · "
                        f"{states.state_name(a['state_code']) or a['state_code']}"
                        f"{' · ' + a['title'] if a['title'] else ''}")


def _disputes(actor):
    pick = _assessment_picker(actor, "rv_disp_a")
    if not pick:
        return
    q = Q.get()
    ds = A.list_disputes(actor, pick["id"])
    if not ds:
        st.info("No open disputes. Disputed items are not scored until resolved.")
    can = authz.allowed(actor, "dispute.resolve", pick["state_code"])
    for d in ds:
        with st.container(border=True):
            st.markdown(f"**{d['item_id']}** {html.escape(q.items[d['item_id']].text)}"
                        f"{' · row ' + html.escape(d['row_key']) if d['row_key'] else ''}")
            options = {r["id"]: f"{r['respondent'] or 'Former user'}"
                       f"{' (' + r['department'] + ')' if r['department'] else ''}: "
                       f"{Q.ANSWER_STATE_LABELS.get(r['state'], r['state'])} — "
                       f"{_fmt_value(r['value'])}" for r in d["responses"]}
            for label in options.values():
                st.markdown("- " + html.escape(label))
            if not can:
                continue
            choice = st.radio("Answer that stands", list(options), format_func=options.get,
                              key=f"dp_c_{d['id']}", index=None)
            note = st.text_input("Reason (required)", key=f"dp_n_{d['id']}")
            if st.button("Resolve", key=f"dp_ok_{d['id']}", disabled=choice is None):
                try:
                    A.resolve_dispute(actor, d["id"], choice, note)
                    st.rerun()
                except (ValueError, authz.PermissionDenied) as exc:
                    st.error(str(exc))


def _expired(actor):
    pick = _assessment_picker(actor, "rv_exp_a")
    if not pick:
        return
    rows = E.due_for_refresh(actor, pick["id"])
    if not rows:
        st.info("No evidence is past its review date.")
        return
    st.caption("Expired evidence carries no weight until the State renews it.")
    st.dataframe([{"Item": r["item_id"], "Type": r["evidence_type"], "Title": r["title"],
                   "Review by": r["review_by"], "Was": E.STATUS_LABELS.get(r["status"])}
                  for r in rows], hide_index=True, width="stretch")


def render():
    actor = context.actor()
    st.title("Review")
    if not authz.allowed(actor, "evidence.verify"):
        st.error("Reviewers only.")
        return
    t1, t2, t3 = st.tabs(["Evidence queue", "Disputes", "Due for refresh"])
    with t1:
        _queue(actor)
    with t2:
        _disputes(actor)
    with t3:
        _expired(actor)
