"""Assessments and questionnaire answers (service layer: every call is authorised)."""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select

from core import questionnaire as Q
from core.database import session_scope
from core.models import Assessment, Response, User, utcnow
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
                          .order_by(Response.updated_at)).all())


def build_answer_set(responses: list[Response]) -> Q.AnswerSet:
    """Effective answers. Where respondents disagree, the item/row is 'disputed' (no
    value) until a reviewer resolves it; nothing is overwritten."""
    q = Q.get()
    grouped: dict[tuple[str, str], list[Response]] = {}
    for r in responses:
        grouped.setdefault((r.item_id, r.row_key or ""), []).append(r)
    aset = Q.AnswerSet()
    for (item_id, row_key), rs in grouped.items():
        item = q.items.get(item_id)
        if item is None:
            continue
        distinct = {(r.answer_state, repr(r.value)) for r in rs}
        if len(distinct) > 1:
            ans = Q.Answer("disputed")
        else:
            r = rs[-1]
            ans = Q.Answer(r.answer_state, r.value, r.text_note, r.na_justification)
        if item.is_table:
            aset.rows.setdefault(item_id, {})[row_key] = ans
        else:
            aset.answers[item_id] = ans
    return aset


def answer_set(actor, assessment_id: int) -> Q.AnswerSet:
    with session_scope() as s:
        a = _get(s, assessment_id)
        authz.require(actor, "assessment.read", a.state_code)
        return build_answer_set(_responses(s, assessment_id))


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
        current = build_answer_set(_responses(s, assessment_id))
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
        audit.record(s, actor.user_id, "answer", "response", resp.id,
                     field=f"{item_id}{'/' + row_key if row_key else ''}", old=old, new=new)
        rid = resp.id
        state_code = a.state_code
    telemetry.log_event(actor, "item_answered", "response", rid, state_code,
                        meta={"item": item_id})
    return rid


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
        a.updated_by, a.updated_at = actor.user_id, utcnow()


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
