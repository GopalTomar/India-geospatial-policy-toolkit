"""Assessments and questionnaire answers (service layer: every call is authorised)."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from core import questionnaire as Q
from core.database import session_scope
from core.models import Assessment, Dispute, Response, User, utcnow
from services import audit, authz, states, telemetry

RUBRIC_VERSION = "rubric_v1"
MODES = ("new", "revision")


class NotFound(LookupError):
    pass


def _get(s, assessment_id: int) -> Assessment:
    a = s.get(Assessment, assessment_id)
    if a is None:
        raise NotFound("Assessment not found.")
    return a


def create_assessment(actor, state_code: str, title: str | None = None,
                      mode: str = "new") -> int:
    authz.require(actor, "assessment.create", state_code)
    if not states.is_valid_state(state_code):
        raise ValueError("Unknown State/UT.")
    if mode not in MODES:
        raise ValueError("Mode must be 'new' or 'revision'.")
    q = Q.get()
    with session_scope() as s:
        a = Assessment(state_code=state_code, title=(title or "").strip()[:200] or None,
                       mode=mode, questionnaire_version=q.version, rubric_version=RUBRIC_VERSION,
                       created_by=actor.user_id, updated_by=actor.user_id)
        s.add(a)
        s.flush()
        audit.record(s, actor.user_id, "create", "assessment", a.id, new={"state": state_code})
        aid = a.id
    telemetry.log_event(actor, "assessment_created", "assessment", aid, state_code)
    return aid


def list_assessments(actor) -> list[dict]:
    if actor is None or not actor.approved:
        raise authz.PermissionDenied("You do not have permission to do this.")
    with session_scope() as s:
        rows = s.scalars(select(Assessment).order_by(Assessment.updated_at.desc())).all()
        return [{"id": a.id, "state_code": a.state_code, "title": a.title, "mode": a.mode,
                 "status": a.status, "updated_at": a.updated_at,
                 "questionnaire_version": a.questionnaire_version}
                for a in rows if authz.allowed(actor, "assessment.read", a.state_code)]


def get_assessment(actor, assessment_id: int) -> dict:
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "assessment.read", a.state_code)
        return {"id": a.id, "state_code": a.state_code, "title": a.title, "mode": a.mode,
                "status": a.status, "questionnaire_version": a.questionnaire_version,
                "rubric_version": a.rubric_version, "created_at": a.created_at,
                "updated_at": a.updated_at, "updated_by": a.updated_by}


def state_of(assessment_id: int) -> str:
    with session_scope() as s:
        return _get(s, assessment_id).state_code


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------
def _responses(s, assessment_id: int) -> list[Response]:
    return list(s.scalars(select(Response).where(Response.assessment_id == assessment_id)
                          .order_by(Response.updated_at, Response.id)).all())


def _aware(ts):
    return ts if ts is None or ts.tzinfo else ts.replace(tzinfo=utcnow().tzinfo)


def _distinct(rs: list[Response]) -> set:
    return {(r.answer_state, repr(r.value)) for r in rs}


def _disputes(s, assessment_id: int) -> list[Dispute]:
    return list(s.scalars(select(Dispute).where(Dispute.assessment_id == assessment_id)
                          .order_by(Dispute.id)).all())


def _fingerprint(rs: list[Response]) -> str:
    """The disputed answers as they stand: who answered, and what."""
    parts = sorted(f"{r.id}|{r.answer_state}|{r.value!r}" for r in rs)
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _valid_resolution(d: Dispute | None, rs: list[Response]) -> Response | None:
    """A reviewer's resolution holds until any respondent changes their answer again
    (or a new respondent answers)."""
    if d is None or d.status != "resolved" or d.resolution_response_id is None:
        return None
    chosen = next((r for r in rs if r.id == d.resolution_response_id), None)
    if chosen is None:
        return None
    if d.resolution_fingerprint:
        return chosen if d.resolution_fingerprint == _fingerprint(rs) else None
    latest = max(_aware(r.updated_at) for r in rs)       # resolutions made before 0005
    return chosen if latest <= _aware(d.resolved_at) else None


def build_answer_set(responses: list[Response],
                     disputes: list[Dispute] | None = None) -> Q.AnswerSet:
    """Effective answers. Where respondents disagree, the item/row is 'disputed' (no
    value, not scored) until a reviewer resolves it; nothing is overwritten."""
    q = Q.get()
    grouped: dict[tuple[str, str], list[Response]] = {}
    for r in responses:
        grouped.setdefault((r.item_id, r.row_key or ""), []).append(r)
    last_resolved = {}
    for d in disputes or []:
        if d.status == "resolved":
            last_resolved[(d.item_id, d.row_key or "")] = d
    aset = Q.AnswerSet()
    for (item_id, row_key), rs in grouped.items():
        item = q.items.get(item_id)
        if item is None:
            continue
        r = rs[-1]
        if len(_distinct(rs)) > 1:
            r = _valid_resolution(last_resolved.get((item_id, row_key)), rs)
        ans = Q.Answer("disputed") if r is None else \
            Q.Answer(r.answer_state, r.value, r.text_note, r.na_justification,
                     respondent_id=r.respondent_id, department=r.department,
                     reported_at=r.updated_at)
        if item.is_table:
            aset.rows.setdefault(item_id, {})[row_key] = ans
        else:
            aset.answers[item_id] = ans
    return aset


def _sync_dispute(s, assessment_id: int, item_id: str, row_key: str) -> None:
    """Open a dispute when respondents disagree; close it when they agree again."""
    rs = list(s.scalars(select(Response).where(
        Response.assessment_id == assessment_id, Response.item_id == item_id,
        Response.row_key == row_key).order_by(Response.id)).all())
    ds = [d for d in _disputes(s, assessment_id) if d.item_id == item_id
          and (d.row_key or "") == row_key]
    open_d = next((d for d in ds if d.status == "open"), None)
    if len(_distinct(rs)) > 1:
        resolved = [d for d in ds if d.status == "resolved"]
        if _valid_resolution(resolved[-1] if resolved else None, rs) is not None:
            return
        if open_d is None:
            s.add(Dispute(assessment_id=assessment_id, item_id=item_id, row_key=row_key,
                          response_ids=[r.id for r in rs]))
        else:
            open_d.response_ids = [r.id for r in rs]
    elif open_d is not None:
        open_d.status, open_d.resolved_at = "agreed", utcnow()
        open_d.note = "Respondents' answers now agree."


def answer_set(actor, assessment_id: int) -> Q.AnswerSet:
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "assessment.read", a.state_code)
    return load_answer_set(assessment_id)


def load_answer_set(assessment_id: int) -> Q.AnswerSet:
    """Internal (no authorisation): callers must have authorised the read already."""
    with session_scope() as s:
        return build_answer_set(_responses(s, assessment_id), _disputes(s, assessment_id))


def save_answer(actor, assessment_id: int, item_id: str, state: str, value=None,
                text: str | None = None, na_justification: str | None = None,
                row_key: str = "", department: str | None = None) -> int:
    """Validate and save the actor's own answer (autosave). Returns the response id."""
    q = Q.get()
    item = q.items.get(item_id)
    if item is None:
        raise Q.AnswerError("Unknown question.")
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "response.write", a.state_code)
        if a.status == "confirmed_locked":
            raise Q.AnswerError("This assessment is locked.")
        current = build_answer_set(_responses(s, assessment_id), _disputes(s, assessment_id))
        if item_id not in Q.visible_items(q, current):
            raise Q.AnswerError("This question is not asked, given the earlier answers.")
        if item.is_table and not row_key:
            raise Q.AnswerError("Choose a table row.")
        if item.is_table and item.table.register and row_key and \
                not row_key.startswith("r-"):
            raise Q.AnswerError("Unknown register row.")
        ans = Q.validate(item, state, value, text, na_justification, row_key)
        resp = s.scalars(select(Response).where(
            Response.assessment_id == assessment_id, Response.item_id == item_id,
            Response.row_key == row_key, Response.respondent_id == actor.user_id)).first()
        old = None
        if resp is None:
            resp = Response(assessment_id=assessment_id, item_id=item_id, row_key=row_key,
                            respondent_id=actor.user_id, department=department)
            s.add(resp)
        else:
            old = {"state": resp.answer_state, "value": resp.value, "text": resp.text_note,
                   "na": resp.na_justification}
        new = {"state": ans.state, "value": ans.value, "text": ans.text,
               "na": ans.na_justification}
        if old == new:
            return resp.id
        resp.answer_state, resp.value = ans.state, ans.value
        resp.text_note, resp.na_justification = ans.text, ans.na_justification
        resp.updated_by, resp.updated_at = actor.user_id, utcnow()
        a.updated_by, a.updated_at = actor.user_id, utcnow()
        s.flush()
        if old is not None and (old["state"], old["value"]) != (new["state"], new["value"]):
            from services import evidence as E
            E.reset_verification(s, assessment_id, item_id, row_key, actor.user_id,
                                 actor.user_id)
        _sync_dispute(s, assessment_id, item_id, row_key)
        audit.record(s, actor.user_id, "answer", "response", resp.id,
                     field=f"{item_id}{'/' + row_key if row_key else ''}", old=old, new=new)
        rid = resp.id
        state_code = a.state_code
    telemetry.log_event(actor, "item_answered", "response", rid, state_code,
                        meta={"item": item_id})
    _recheck(actor, assessment_id, f"Answer changed ({item_id})")
    return rid


def _recheck(actor, assessment_id: int, reason: str) -> None:
    from services import workflow
    workflow.recheck(actor, assessment_id, reason)


def new_register_row_key() -> str:
    return "r-" + secrets.token_hex(4)


def remove_register_row(actor, assessment_id: int, item_id: str, row_key: str) -> None:
    item = Q.get().items.get(item_id)
    if item is None or not item.is_table or not item.table.register:
        raise Q.AnswerError("Only register rows can be removed.")
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "response.write", a.state_code)
        resp = s.scalars(select(Response).where(
            Response.assessment_id == assessment_id, Response.item_id == item_id,
            Response.row_key == row_key, Response.respondent_id == actor.user_id)).first()
        if resp is None:
            return
        audit.record(s, actor.user_id, "remove_row", "response", resp.id,
                     field=f"{item_id}/{row_key}", old={"value": resp.value})
        s.delete(resp)
        s.flush()
        _sync_dispute(s, assessment_id, item_id, row_key)
        a.updated_by, a.updated_at = actor.user_id, utcnow()
    _recheck(actor, assessment_id, f"Register row removed ({item_id})")


@dataclass
class Edited:
    by_name: str | None
    at: datetime | None


def last_edited(actor, assessment_id: int) -> dict[str, Edited]:
    """'Last edited by/at' per item (and '' for the whole assessment)."""
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "assessment.read", a.state_code)
        rs = _responses(s, assessment_id)
        ids = {r.updated_by for r in rs if r.updated_by}
        names = {u.id: u.full_name for u in s.scalars(select(User).where(User.id.in_(ids)))} \
            if ids else {}
    out: dict[str, Edited] = {}
    for r in rs:
        e = Edited(names.get(r.updated_by), r.updated_at)
        prev = out.get(r.item_id)
        if prev is None or (e.at and prev.at and e.at >= prev.at):
            out[r.item_id] = e
        whole = out.get("")
        if whole is None or (e.at and whole.at and e.at >= whole.at):
            out[""] = e
    return out


def progress(actor, assessment_id: int) -> dict:
    """Per dimension: visible items, items with any recorded state, real answers."""
    q = Q.get()
    aset = answer_set(actor, assessment_id)
    visible = Q.visible_items(q, aset)
    out = {}
    for dim in q.dimensions:
        vis = [i for i in visible if q.items[i].dimension == dim]
        recorded = [i for i in vis if (i in aset.answers) or aset.rows.get(i)]
        answered = [i for i in vis if aset.is_answered(q.items[i])]
        out[dim] = {"visible": len(vis), "recorded": len(recorded), "answered": len(answered)}
    return out


# ---------------------------------------------------------------------------
# WS-F: disputes
# ---------------------------------------------------------------------------
def list_disputes(actor, assessment_id: int, status: str | None = "open") -> list[dict]:
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "assessment.read", a.state_code)
        out = []
        for d in _disputes(s, assessment_id):
            if status and d.status != status:
                continue
            rs = [s.get(Response, rid) for rid in d.response_ids or []]
            names = {u.id: u.full_name for u in s.scalars(select(User).where(
                User.id.in_([r.respondent_id for r in rs if r])))}
            out.append({"id": d.id, "item_id": d.item_id, "row_key": d.row_key,
                        "status": d.status, "note": d.note, "created_at": d.created_at,
                        "resolution_response_id": d.resolution_response_id,
                        "responses": [{"id": r.id, "respondent": names.get(r.respondent_id),
                                       "department": r.department, "state": r.answer_state,
                                       "value": r.value, "text": r.text_note,
                                       "updated_at": r.updated_at} for r in rs if r]})
        return out


def resolve_dispute(actor, dispute_id: int, response_id: int, note: str) -> None:
    """Reviewer chooses which respondent's answer stands; the others are kept."""
    note = (note or "").strip()[:1000]
    if not note:
        raise ValueError("Record why this answer was chosen.")
    with session_scope() as s:
        d = s.get(Dispute, dispute_id)
        if d is None:
            raise NotFound("Dispute not found.")
        a = _get(s, d.assessment_id)
        authz.require(actor, "dispute.resolve", a.state_code)
        if d.status != "open":
            raise ValueError("This dispute is already closed.")
        if response_id not in (d.response_ids or []):
            raise ValueError("Choose one of the disputed answers.")
        rs = list(s.scalars(select(Response).where(
            Response.assessment_id == d.assessment_id, Response.item_id == d.item_id,
            Response.row_key == (d.row_key or ""))).all())
        d.status, d.resolution_response_id = "resolved", response_id
        d.resolution_fingerprint = _fingerprint(rs)
        d.resolved_by, d.resolved_at, d.note = actor.user_id, utcnow(), note
        audit.record(s, actor.user_id, "resolve", "dispute", d.id,
                     field=f"{d.item_id}{'/' + d.row_key if d.row_key else ''}",
                     new={"response_id": response_id})
        state_code, item_id, aid = a.state_code, d.item_id, a.id
    telemetry.log_event(actor, "dispute_resolved", "dispute", dispute_id, state_code,
                        meta={"item": item_id})
    _recheck(actor, aid, f"Dispute resolved ({item_id})")


def disputed_items(assessment_id: int) -> set[tuple[str, str]]:
    """(item, row) pairs currently disputed (internal use by evidence and scoring)."""
    with session_scope() as s:
        aset = build_answer_set(_responses(s, assessment_id), _disputes(s, assessment_id))
    out = {(i, "") for i, a in aset.answers.items() if a.state == "disputed"}
    out |= {(i, rk) for i, rows in aset.rows.items() for rk, a in rows.items()
            if a.state == "disputed"}
    return out
