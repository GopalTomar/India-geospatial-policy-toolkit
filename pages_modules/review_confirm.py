"""Review and confirm: the five-stage workflow (confirmed decisions §3)."""
from __future__ import annotations

import streamlit as st

from core import questionnaire as Q
from core import toolkit
from services import authz, llm, polish
from services import deliverables as D
from services import policy_builder as P
from services import workflow as W
from ui import context
from ui.format import md


def confirmation_banner(actor, assessment_id: int) -> None:
    """Shown wherever the assessment is edited: the state of the latest confirmation."""
    vs = W.versions(actor, assessment_id)
    if not vs:
        return
    v = vs[-1]
    if v.valid:
        st.success(f"Version {v.version_no} was confirmed on {v.confirmed_at:%d %b %Y}. "
                   "Changes that alter the draft will require confirmation again.")
    else:
        st.warning(f"Version {v.version_no} is no longer confirmed: {v.invalidated_reason} "
                   f"({v.invalidated_at:%d %b %Y}). Review the changes and confirm again.")


def _stage_assess(actor, aid, st_):
    m = st_.meter
    c = st.columns(4)
    c[0].metric("Questions asked", m.asked)
    c[1].metric("Answered", m.answered)
    c[2].metric("Documented", m.documented)
    c[3].metric("Verified", m.verified)
    st.progress(m.answered / m.asked if m.asked else 0.0,
                text=f"{m.answered} of {m.asked} answered")
    if st_.awaiting_decisions:
        st.warning("Gap decisions awaiting: " + ", ".join(st_.awaiting_decisions))
    if st_.open_disputes:
        st.warning("Disputed answers to resolve: " + ", ".join(st_.open_disputes))
    st.caption(f"Data still required: {st_.data_requests} item(s) (see the Data Request list).")
    c = st.columns(2)
    if c[0].button("Open the questionnaire"):
        toolkit.nav_to("assessment")
    if c[1].button("Open gaps and selection"):
        toolkit.nav_to("gaps")


def _polish_controls(actor, aid, sec, polished: set[int], why: str | None):
    if not any(p.kind in P.POLISHABLE_KINDS for p in sec.paragraphs):
        return
    key = f"prop_{aid}_{sec.number}"
    cols = st.columns([1, 1, 3])
    if sec.number in polished:
        cols[0].caption("Wording polished by AI, fact-checked and accepted.")
        if cols[1].button("Revert to template wording", key=f"revert_{aid}_{sec.number}"):
            polish.revert(actor, aid, sec.number)
            st.session_state.pop(key, None)
            st.rerun()
    if cols[0 if sec.number not in polished else 2].button(
            "Polish wording (AI)", key=f"polish_{aid}_{sec.number}", disabled=why is not None,
            help=llm.MESSAGES[why] if why else "Suggests clearer wording for this section's "
            "provisions. Facts, quotes and placeholders cannot change."):
        with st.spinner("Asking the AI and checking every fact…"):
            st.session_state[key] = polish.propose(actor, aid, sec.number)
    prop = st.session_state.get(key)
    if prop is None:
        return
    if not prop.ok:
        st.warning(prop.message or llm.MESSAGES["error"])
        if prop.problems:
            with st.expander("Why it was rejected"):
                for x in prop.problems:
                    st.markdown(f"- {md(x)}")
        return
    with st.container(border=True):
        st.markdown("**Suggested wording** (template on the left, AI on the right)")
        for o, n in zip(prop.original, prop.polished, strict=True):
            a, b = st.columns(2)
            a.markdown(md(o))
            b.markdown(md(n))
        if prop.message:
            st.caption(prop.message)
        c1, c2 = st.columns(2)
        if c1.button("Use this wording", key=f"accept_{aid}_{sec.number}", type="primary"):
            try:
                polish.accept(actor, aid, prop)
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.pop(key, None)
                st.rerun()
        if c2.button("Keep the template wording", key=f"discard_{aid}_{sec.number}"):
            st.session_state.pop(key, None)
            st.rerun()


def _render_policy(pkg, actor=None, aid=None):
    d = pkg.draft
    st.markdown(f"**{d.label}**")
    st.header(md(d.title))
    can_polish = actor is not None and authz.allowed(actor, "llm.polish", pkg.inputs.state_code)
    if can_polish:
        why = polish.availability(actor)
        polished = polish.polished_sections(actor, aid)
        if why == "off":
            st.caption("AI polishing is switched off: all wording comes from the templates.")
            can_polish = False
        elif why:
            st.info(llm.MESSAGES[why])
    for s in d.sections:
        st.subheader(f"{s.number}. {s.title}")
        if can_polish:
            _polish_controls(actor, aid, s, polished, why)
        for p in s.paragraphs:
            refs = "".join(f" [{i}]" for i in p.footnote_ids)
            st.markdown(f"{p.number}&nbsp;&nbsp;{md(p.text)}{refs}")
            src = []
            if p.item_ids:
                src.append("question " + ", ".join(p.item_ids))
            if p.clause_id:
                src.append(f"clause {p.clause_id}" + (f" ({p.variant})" if p.variant else ""))
            if p.polished:
                src.append("AI-polished wording")
            if src:
                st.caption("Source: " + " · ".join(src))
    if d.footnotes:
        st.subheader("Notes")
        for f in d.footnotes:
            st.caption(f"[{f.id}] {md(f.text)}")


def _stage_preview(actor, aid):
    pkg = W.preview(actor, aid)
    q = Q.get()
    items = sorted({i for p in pkg.draft.paragraphs() for i in p.item_ids},
                   key=lambda i: tuple(int(x) for x in i.split(".")))
    c = st.columns([3, 1])
    pick = c[0].selectbox("Go to the question behind a paragraph", items, index=None,
                          format_func=lambda i: f"{i} {q.items[i].text[:80]}")
    if c[1].button("Go", disabled=pick is None):
        st.session_state["focus_item"] = pick
        toolkit.nav_to("assessment")
    t1, t2, t3 = st.tabs(["Proposed policy", "Selected interventions", "Outstanding issues"])
    with t1:
        _render_policy(pkg, actor, aid)
    with t2:
        chosen = [g for g in pkg.inputs.gaps if g.needs_decision and g.selected]
        if not chosen:
            st.info("No gap has been selected for this policy yet.")
        for g in chosen:
            st.markdown(f"- **{g.code}** {md(g.title)}" + (f" — {md(g.row_label)}"
                                                           if g.row_label else ""))
        st.caption(f"Roadmap actions: {len(pkg.roadmap.actions)}. Legal register rows for "
                   f"review: {len(pkg.register.unresolved)}.")
    with t3:
        issues = list(pkg.draft.outstanding)
        issues += [f"Legal register {r.requirement.id}: {r.display_status}"
                   + ("" if r.confirmed else " (not confirmed)") for r in pkg.register.unresolved]
        issues += [f"Source {s.id} last checked over 180 days ago"
                   for s in pkg.register.stale_sources]
        for i in issues:
            st.markdown(f"- {md(i)}")
        st.markdown(f"- {len(pkg.draft.data_requests)} item(s) of data still required")


def _stage_changes(actor, aid):
    cs = W.change_summary(actor, aid)
    if cs.against_version is None:
        st.info("Nothing has been confirmed yet, so there is nothing to compare against. "
                "Answers are always kept; the draft is regenerated from them on every visit.")
        return
    if cs.empty:
        st.success(f"No changes since version {cs.against_version}.")
        return
    st.markdown(f"Changes since version {cs.against_version}:")
    if cs.changed_items:
        st.markdown("**Questions changed:** " + ", ".join(cs.changed_items))
    for k, v in cs.affected.items():
        if v:
            st.caption(f"Affected {k}: " + ", ".join(v))
    for title, rows in (("Paragraphs added", cs.paragraphs_added),
                        ("Paragraphs removed", cs.paragraphs_removed),
                        ("Roadmap actions added", cs.actions_added),
                        ("Roadmap actions removed", cs.actions_removed),
                        ("Score changes", cs.score_changes),
                        ("Legal register changes", cs.register_changes),
                        ("Gap changes", cs.gap_changes)):
        if rows:
            with st.expander(f"{title} ({len(rows)})"):
                for r in rows:
                    st.markdown(f"- {md(r)}")


def _stage_confirm(actor, aid, st_):
    if st_.blockers:
        for b in st_.blockers:
            st.warning(b)
    if not authz.allowed(actor, "version.confirm", W._state(aid)):
        return
    ticked = st.checkbox(W.CONFIRM_TEXT, key=f"confirm_{aid}")
    if st.button("Confirm and generate", type="primary",
                 disabled=not (ticked and st_.can_confirm)):
        try:
            n = W.confirm(actor, aid, W.CONFIRM_TEXT, ticked)
            st.session_state[f"confirmed_{aid}"] = n
            st.rerun()
        except (W.WorkflowError, authz.PermissionDenied) as exc:
            st.error(str(exc))
    n = st.session_state.pop(f"confirmed_{aid}", None)
    if n:
        st.success(f"Version {n} confirmed. It is labelled “FINAL DRAFT — not an approved "
                   "policy”.")


MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pdf": "application/pdf", "md": "text/markdown", "json": "application/json",
        "txt": "text/plain", "zip": "application/zip"}


def _record(actor, aid, pf, name):
    D.record_download(actor, aid, pf, name)


def _stage_download(actor, aid):
    vs = W.versions(actor, aid)
    valid = [v for v in vs if v.valid]
    if vs:
        st.dataframe([{"Version": v.version_no, "Confirmation": v.confirmation_text,
                       "Status": "Valid" if v.valid else f"Invalidated: {v.invalidated_reason}",
                       "Content hash": v.content_hash[:16] + "…"} for v in vs],
                     hide_index=True, width="stretch")
    options = []
    if valid:
        options.append(f"Confirmed version {valid[0].version_no} (FINAL DRAFT)")
    options.append("Current preview (DRAFT FOR REVIEW)")
    choice = st.radio("Generate from", options, key=f"dl_src_{aid}")
    source = "confirmed" if choice.startswith("Confirmed") else "preview"
    if source == "preview":
        st.caption("A preview is not confirmed. Every file is labelled DRAFT FOR REVIEW.")
    else:
        st.caption("Confirmed versions are kept unchanged. Files are labelled “FINAL DRAFT — "
                   "not an approved policy”.")
    cache_key = f"pkg_{aid}_{source}"
    if st.button("Prepare the six deliverables", key=f"dl_go_{aid}", type="primary"):
        try:
            with st.spinner("Generating the package…"):
                st.session_state[cache_key] = D.generate(actor, aid, source)
        except (W.WorkflowError, authz.PermissionDenied) as exc:
            st.error(str(exc))
            return
    pf = st.session_state.get(cache_key)
    if pf is None:
        st.info("Files are generated on request and are not stored; only their checksums are "
                "kept.")
        return
    for w in pf.warnings:
        st.warning(w)
    st.download_button(f"Download everything ({pf.zip_name})", pf.zip_bytes, pf.zip_name,
                       MIME["zip"], key=f"dl_zip_{aid}", type="primary",
                       on_click=_record, args=(actor, aid, pf, pf.zip_name))
    for n, (_key, title, exts) in enumerate(D.DELIVERABLES, 1):
        cols = st.columns([3] + [1] * len(exts))
        cols[0].markdown(f"**{n}. {md(title)}**")
        for c, ext in zip(cols[1:], exts, strict=True):
            name = f"{pf.state_code}_{n}_{title.replace(' ', '_')}.{ext}"
            c.download_button(ext.upper(), pf.files[name], name, MIME[ext],
                              key=f"dl_{aid}_{name}", on_click=_record,
                              args=(actor, aid, pf, name))
    cols = st.columns(2)
    for c, name in zip(cols, ("package.json", "MANIFEST.txt"), strict=True):
        c.download_button(name, pf.files[name], name, MIME[name.rsplit(".", 1)[1]],
                          key=f"dl_{aid}_{name}", on_click=_record, args=(actor, aid, pf, name))
    st.caption(f"Content hash {pf.content_hash}. Generated {pf.generated_at:%d %b %Y %H:%M} UTC.")


def render():
    from pages_modules.assessment import _pick_assessment

    actor = context.actor()
    st.title("Review and confirm")
    pick = _pick_assessment(actor)
    if not pick:
        return
    aid = pick["id"]
    if not authz.allowed(actor, "preview.view", pick["state_code"]):
        st.info("Your role cannot open the preview for this assessment.")
        return
    confirmation_banner(actor, aid)
    st_ = W.status(actor, aid)
    labels = [f"{n}. {t}" for n, (_, t) in enumerate(W.STAGES, 1)]
    wanted = st.session_state.pop("workflow_stage", None)     # set by the sidebar stepper
    keys = [k for k, _ in W.STAGES]
    if wanted in keys:
        st.session_state[f"stage_{aid}"] = labels[keys.index(wanted)]
    stage = st.radio("Stage", labels, horizontal=True, key=f"stage_{aid}",
                     label_visibility="collapsed")
    key = W.STAGES[labels.index(stage)][0]
    st.session_state[f"stage_key_{aid}"] = key
    if key == "assess":
        _stage_assess(actor, aid, st_)
    elif key == "preview":
        _stage_preview(actor, aid)
    elif key == "changes":
        _stage_changes(actor, aid)
    elif key == "confirm":
        _stage_confirm(actor, aid, st_)
    else:
        _stage_download(actor, aid)
