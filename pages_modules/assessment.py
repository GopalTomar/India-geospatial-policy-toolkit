"""Questionnaire v2 with evidence: conditional display, autosave, resume, glossary tips."""
from __future__ import annotations

from datetime import date

import streamlit as st

from core import questionnaire as Q
from core import storage
from services import assessments as A
from services import authz, scoring, states
from services import evidence as E
from services import workflow as W
from ui import components as C
from ui import context
from ui.format import md

STATE_CHOICES = {"answered": "Answer", "do_not_know": "Do not know",
                 "not_applicable": "Not applicable", "skipped": "Skip for now"}
STATUS_CHIP = {"verified": "✔ Verified", "documented_unverified": "◐ Documented, unverified",
               "self_declared": "○ Self-declared", "disputed": "⚠ Disputed",
               "expired": "⌛ Expired", "returned": "↩ Returned by reviewer"}


def _glossary_help(q: Q.Questionnaire, item: Q.Item) -> str | None:
    parts = []
    for t in item.glossary:
        g = q.term(t)
        if g:
            parts.append(f"**{g['term']}**: {g['definition']}")
    return "\n\n".join(parts) or None


def _err_key(aid, item_id, row=""):
    return f"err_{aid}_{item_id}_{row}"


def _save(actor, aid, item_id, state, value=None, text=None, na=None, row_key=""):
    k = _err_key(aid, item_id, row_key)
    try:
        A.save_answer(actor, aid, item_id, state, value, text, na, row_key)
        st.session_state.pop(k, None)
    except (Q.AnswerError, authz.PermissionDenied) as exc:
        st.session_state[k] = str(exc)


# --- callbacks (autosave) ----------------------------------------------------
def _cb_item(actor, aid, item: Q.Item):
    base = f"q_{aid}_{item.id}"
    state = st.session_state.get(f"{base}_state", "answered")
    text = st.session_state.get(f"{base}_text")
    na = st.session_state.get(f"{base}_na")
    if state != "answered":
        if state == "not_applicable" and not (na or "").strip():
            return  # wait for the justification
        _save(actor, aid, item.id, state, None, text, na)
        return
    value = st.session_state.get(f"{base}_val")
    if value in (None, [], ""):
        return  # nothing chosen yet: nothing to save
    _save(actor, aid, item.id, "answered", value, text)


def _cb_row(actor, aid, item: Q.Item, row_key: str):
    base = f"q_{aid}_{item.id}_{row_key}"
    state = st.session_state.get(f"{base}_state", "answered")
    if state != "answered":
        _save(actor, aid, item.id, state, row_key=row_key,
              na=st.session_state.get(f"{base}_na"))
        return
    value = {}
    for col in item.table.columns:
        v = st.session_state.get(f"{base}_{col.key}")
        if v not in (None, ""):
            value[col.key] = v
    label = st.session_state.get(f"{base}_label")
    if label:
        value["row_label"] = label
    if value:
        _save(actor, aid, item.id, "answered", value, row_key=row_key)


# --- rendering ---------------------------------------------------------------
def _render_choice(actor, aid, item, ans, can_write):
    base = f"q_{aid}_{item.id}"
    current = ans.value if ans and ans.state == "answered" else None
    if item.type == "single":
        st.radio("Answer", item.options, key=f"{base}_val", label_visibility="collapsed",
                 index=item.options.index(current) if current in item.options else None,
                 on_change=_cb_item, args=(actor, aid, item), disabled=not can_write)
    else:
        if item.type == "ranked":
            st.caption("Choose in order of priority: the first one you pick is the highest.")
        st.multiselect("Answer", item.options, default=current or [], key=f"{base}_val",
                       label_visibility="collapsed", on_change=_cb_item,
                       args=(actor, aid, item), disabled=not can_write,
                       placeholder="Choose one or more options")


def _render_table(actor, aid, item, aset, can_write):
    table = item.table
    rows = aset.rows.get(item.id, {})
    if table.register:
        keys = list(rows.keys()) + st.session_state.get(f"newrows_{aid}_{item.id}", [])
        row_defs = [(k, None) for k in dict.fromkeys(keys)]
    else:
        row_defs = [(r.key, r) for r in table.rows]
    for row_key, row in row_defs:
        ans = rows.get(row_key)
        val = (ans.value or {}) if ans and ans.state == "answered" else {}
        base = f"q_{aid}_{item.id}_{row_key}"
        with st.container(border=True):
            title = row.label if row else (val.get("system_name") or "New system")
            st.markdown(f"**{md(title)}**" + (" — ⚠ respondents disagree"
                                                      if ans and ans.state == "disputed" else ""))
            if row and row.label_editable:
                st.text_input("Specify", value=val.get("row_label", ""), key=f"{base}_label",
                              on_change=_cb_row, args=(actor, aid, item, row_key),
                              disabled=not can_write)
            rstate = ans.state if ans and ans.state in STATE_CHOICES else "answered"
            st.radio("Row status", ["answered", "do_not_know", "skipped"],
                     format_func=STATE_CHOICES.get, horizontal=True, key=f"{base}_state",
                     index=["answered", "do_not_know", "skipped"].index(rstate)
                     if rstate in ("answered", "do_not_know", "skipped") else 0,
                     on_change=_cb_row, args=(actor, aid, item, row_key),
                     disabled=not can_write, label_visibility="collapsed")
            if st.session_state.get(f"{base}_state", rstate) != "answered":
                continue
            cols = st.columns(len(table.columns))
            for c, col in zip(cols, table.columns, strict=True):
                if not Q.column_visible(col, val):
                    c.caption(f"{col.label}: not needed")
                    continue
                k = f"{base}_{col.key}"
                help_ = col.note
                if col.type == "single":
                    c.selectbox(col.label, col.options, key=k, help=help_,
                                index=col.options.index(val[col.key])
                                if val.get(col.key) in col.options else None,
                                on_change=_cb_row, args=(actor, aid, item, row_key),
                                disabled=not can_write, placeholder="Choose")
                elif col.type == "number":
                    c.number_input(col.label, min_value=0, step=1, value=val.get(col.key),
                                   key=k, help="Leave blank if not known; do not estimate.",
                                   on_change=_cb_row, args=(actor, aid, item, row_key),
                                   disabled=not can_write)
                else:
                    c.text_input(col.label, value=val.get(col.key, ""), key=k,
                                 on_change=_cb_row, args=(actor, aid, item, row_key),
                                 disabled=not can_write)
            if table.register and can_write and st.button("Remove this row",
                                                          key=f"{base}_rm"):
                A.remove_register_row(actor, aid, item.id, row_key)
                st.rerun()
            err = st.session_state.get(_err_key(aid, item.id, row_key))
            if err:
                st.error(err)
    if table.register and can_write and st.button("Add a system", key=f"add_{aid}_{item.id}"):
        st.session_state.setdefault(f"newrows_{aid}_{item.id}", []).append(
            A.new_register_row_key())
        st.rerun()


def _render_evidence(actor, aid, item, state_code):
    ev = E.list_evidence(actor, aid, item.id)
    label = f"Evidence ({len(ev)})" if ev else "Evidence (none yet)"
    with st.expander(label):
        for e in ev:
            status = e.get("effective_status", e["status"])
            chip = STATUS_CHIP.get(status, status) + (f" ({e['confidence']})"
                                                      if status == "verified" else "")
            st.markdown(
                f"{chip} · **{md(e['evidence_type'])}**"
                f"{' — ' + md(e['title']) if e['title'] else ''}"
                f"{' · ' + md(e['issuer']) if e['issuer'] else ''}"
                f"{' · ' + e['date'].isoformat() if e['date'] else ''}"
                f"{' · row ' + md(e['row_key']) if e['row_key'] else ''}")
            if e["excerpt"]:
                st.caption(f"“{md(e['excerpt'])}”" + (f" ({md(e['page_clause'])})"
                                                      if e["page_clause"] else ""))
            if e["url"]:
                st.caption(md(e["url"]))
            if e["has_file"] and authz.allowed(actor, "evidence.download", state_code):
                if st.button("Open attached file", key=f"open_{e['id']}"):
                    f = E.open_file(actor, e["id"])
                    if "url" in f:
                        st.link_button("Download (link valid for 2 minutes)", f["url"])
                    else:
                        st.download_button("Download file", f["data"], file_name=f["name"],
                                           mime=f["mime"], key=f"dl_{e['id']}")
            if e["return_note"]:
                st.warning(f"Returned by reviewer: {e['return_note']}")
        if not authz.allowed(actor, "evidence.upload", state_code):
            return
        st.caption(storage.PERSONAL_DATA_WARNING)
        with st.form(f"ev_{aid}_{item.id}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            etype = c1.selectbox("Evidence type", E.EVIDENCE_TYPES)
            row_key = ""
            if item.is_table:
                opts = [""] + ([r.key for r in item.table.rows] if not item.table.register
                               else list(A.answer_set(actor, aid).rows.get(item.id, {})))
                row_key = c2.selectbox("Row (optional)", opts,
                                       format_func=lambda k: "Whole table" if not k else k)
            title = st.text_input("Title of the instrument, exactly as printed")
            c3, c4 = st.columns(2)
            issuer = c3.text_input("Issuing authority, as printed")
            idate = c4.date_input("Date on the instrument", value=None,
                                  max_value=date.today(), format="DD/MM/YYYY")
            url = st.text_input("Web address (URL)")
            page = st.text_input("Page and clause")
            excerpt = st.text_area("Supporting excerpt (up to 300 characters, copied from "
                                   "the source)", max_chars=E.EXCERPT_MAX)
            up = st.file_uploader("Upload the document (PDF, DOCX, XLSX, CSV, PNG, JPG)",
                                  type=["pdf", "docx", "xlsx", "csv", "png", "jpg", "jpeg"])
            if st.form_submit_button("Add evidence"):
                try:
                    E.add_evidence(actor, aid, item.id, etype, title, issuer, idate, url, page,
                                   excerpt, row_key=row_key,
                                   upload=(up.getvalue(), up.name) if up else None)
                    st.success("Evidence added.")
                    st.rerun()
                except (E.EvidenceError, storage.UploadError, authz.PermissionDenied) as exc:
                    st.error(str(exc))


def _render_item(actor, aid, q, item, aset, edited, state_code, can_write):
    with st.container(border=True):
        st.markdown(f"**{item.id}** {md(item.text)}",
                    help=_glossary_help(q, item))
        if item.help:
            st.caption(item.help)
        ed = edited.get(item.id)
        if ed and ed.at:
            st.caption(f"Last edited by {ed.by_name or 'a former user'} on "
                       f"{ed.at.strftime('%d %b %Y, %H:%M')} UTC")
        if item.is_table:
            _render_table(actor, aid, item, aset, can_write)
        else:
            ans = aset.answers.get(item.id)
            base = f"q_{aid}_{item.id}"
            if ans and ans.state == "disputed":
                st.warning("Respondents gave different answers. A reviewer will resolve "
                           "this; until then the item is not scored.")
            choices = [s for s in STATE_CHOICES
                       if s != "not_applicable" or item.not_applicable_allowed]
            cur = ans.state if ans and ans.state in choices else "answered"
            st.radio("How will you answer?", choices, format_func=STATE_CHOICES.get,
                     horizontal=True, key=f"{base}_state", index=choices.index(cur),
                     on_change=_cb_item, args=(actor, aid, item), disabled=not can_write,
                     label_visibility="collapsed")
            mode = st.session_state.get(f"{base}_state", cur)
            if mode == "answered":
                _render_choice(actor, aid, item, ans, can_write)
                if Q.follow_up_visible(item, aset) or (
                        item.follow_up and ans and ans.text):
                    st.text_area(item.follow_up.prompt, value=(ans.text if ans else "") or "",
                                 key=f"{base}_text", on_change=_cb_item,
                                 args=(actor, aid, item), disabled=not can_write,
                                 max_chars=Q.MAX_TEXT)
            elif mode == "not_applicable":
                st.text_input("Why is this question not applicable? (required)",
                              value=(ans.na_justification if ans else "") or "",
                              key=f"{base}_na", on_change=_cb_item, args=(actor, aid, item),
                              disabled=not can_write)
            err = st.session_state.get(_err_key(aid, item.id))
            if err:
                st.error(err)
        _render_evidence(actor, aid, item, state_code)


def new_assessment_form(actor, expanded: bool = False) -> None:
    if not (authz.allowed(actor, "assessment.create") or any(
            authz.allowed(actor, "assessment.create", c) for c in actor.state_codes)):
        return
    with st.expander("Start a new assessment", expanded=expanded):
        options = [(c, n) for c, n in states.available_states()
                   if authz.allowed(actor, "assessment.create", c)]
        with st.form("new_assessment"):
            state = st.selectbox("State/UT", options, format_func=lambda p: p[1])
            title = st.text_input("Title (optional)")
            mode = st.radio("Package mode", A.MODES, horizontal=True,
                            format_func={"new": "New policy",
                                         "revision": "Revision of an existing policy"}.get)
            if st.form_submit_button("Create assessment", type="primary") and state:
                aid = A.create_assessment(actor, state[0], title, mode)
                st.session_state["assessment_id"] = aid
                st.rerun()


def _pick_assessment(actor):
    items = A.list_assessments(actor)
    new_assessment_form(actor, expanded=not items)
    if not items:
        st.info("No assessments are available to you yet. An analyst creates an assessment "
                "for a State/UT; its State representative then answers it.")
        return None
    ids = [a["id"] for a in items]
    current = st.session_state.get("assessment_id")
    idx = ids.index(current) if current in ids else 0
    pick = st.selectbox("Assessment", items, index=idx,
                        format_func=lambda a: f"#{a['id']} · "
                        f"{states.state_name(a['state_code']) or a['state_code']}"
                        f"{' · ' + a['title'] if a['title'] else ''}")
    st.session_state["assessment_id"] = pick["id"]
    return pick


def render():
    actor = context.actor()
    st.title("Questionnaire and evidence")
    st.caption("Answers save automatically. You can stop at any time and resume later. "
               "Use 'Do not know' rather than guessing: unknown values stay blank.")
    pick = _pick_assessment(actor)
    if not pick:
        return
    aid, state_code = pick["id"], pick["state_code"]
    can_write = authz.allowed(actor, "response.write", state_code)
    if not can_write:
        st.info("You can read this assessment. Only the State representative can answer.")
    q = Q.get()
    from pages_modules.review_confirm import confirmation_banner
    confirmation_banner(actor, aid)
    focus = st.session_state.pop("focus_item", None)
    if focus in q.items:
        it = q.items[focus]
        st.info(f"From the policy preview: question {focus} is in tab {it.dimension} "
                f"({q.dimensions[it.dimension]}). {it.text}")
    aset = A.answer_set(actor, aid)
    visible = Q.visible_items(q, aset)
    edited = A.last_edited(actor, aid)
    prog = A.progress(actor, aid)
    whole = edited.get("")
    if whole and whole.at:
        st.caption(f"Last edited by {whole.by_name or 'a former user'} on "
                   f"{whole.at.strftime('%d %b %Y, %H:%M')} UTC")
    with st.expander("Evidence by dimension"):
        C.evidence_meter(W.progress(actor, aid).by_dimension, q.dimensions)
    _render_scores(actor, aid)
    pending = {pf.item_id: pf for pf in Q.pending_follow_ons(q, aset)}
    tabs = st.tabs([f"{d}. {t}  ({prog[d]['answered']}/{prog[d]['visible']})"
                    for d, t in q.dimensions.items()])
    for tab, dim in zip(tabs, q.dimensions, strict=True):
        with tab:
            for item in q.by_dimension(dim):
                if item.id in visible:
                    _render_item(actor, aid, q, item, aset, edited, state_code, can_write)
            waiting = [pending[i.id] for i in q.by_dimension(dim) if i.id in pending]
            for pf in waiting:
                st.info(f"{pf.item_id} {q.items[pf.item_id].text} — {pf.note} "
                        "(listed in the Data Request list).")
            hidden = [i.id for i in q.by_dimension(dim)
                      if i.id not in visible and i.id not in pending]
            if hidden:
                st.caption("Not asked, given the answers so far: " + ", ".join(hidden))


STATUS_TEXT = {"published": "Published", "provisional": "Provisional: evidence quality below "
               "threshold", "insufficient": "Insufficient evidence: too few items answered"}


def _fmt(x, pct=False):
    if x is None:
        return "—"
    return f"{x * 100:.0f}%" if pct else f"{x:.0f}"


def _render_scores(actor, aid):
    r = scoring.score_assessment(actor, aid)
    with st.expander("Readiness scores (preview)"):
        st.caption(f"Rubric {r.rubric_version} ({r.rubric_status}). {scoring.CLAIMED_LABEL}"
                   ": it counts every answer as reported and is not the State's readiness "
                   "score. Evidenced scores count only Verified and Documented answers and "
                   "are shown for a dimension only when it has coverage ≥ "
                   f"{r.thresholds['coverage']:.0%} and evidence quality ≥ "
                   f"{r.thresholds['evidence_quality']:.2f}. The tier needs every dimension "
                   "to pass.")
        st.dataframe([{"Dimension": f"{d.dimension}. {d.title}",
                       scoring.CLAIMED_LABEL: _fmt(d.claimed),
                       "Evidenced score": scoring.evidenced_text(d.evidenced_shown, 0),
                       "Coverage": _fmt(d.coverage, True),
                       "Evidence quality": "—" if d.evidence_quality is None
                       else f"{d.evidence_quality:.2f}",
                       "Status": STATUS_TEXT[d.status]} for d in r.dimensions.values()],
                     hide_index=True, width="stretch")
        if r.tier_status == "published":
            st.success(f"Tier: {r.tier} (evidenced composite "
                       f"{r.evidenced_composite_shown:.0f}/100). {scoring.CLAIMED_LABEL}: "
                       f"{r.claimed_composite:.0f}/100.")
        elif r.tier_status == "provisional":
            st.info("Tier withheld: provisional until more answers are verified.")
        else:
            st.info("Tier withheld: insufficient evidence.")
