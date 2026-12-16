"""Evidence records attached to answers (WS-E: capture and upload; WS-F adds review)."""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlparse

from sqlalchemy import select

import config
from core import questionnaire as Q
from core import storage
from core.database import session_scope
from core.models import Assessment, Evidence, Response, utcnow, utctoday
from services import audit, authz, telemetry

EVIDENCE_TYPES = (
    "Act", "Rules", "Gazette notification", "Government Order", "Office Memorandum",
    "Cabinet decision", "Official web page", "Uploaded document", "Official statement",
    "Self-declared",
)
STATUS_LABELS = {
    "verified": "Verified", "documented_unverified": "Documented, unverified",
    "self_declared": "Self-declared", "disputed": "Disputed", "expired": "Expired",
}
REVIEW_PERIOD_DAYS = 365  # default refresh: 12 months
EXCERPT_MAX = 300


class EvidenceError(ValueError):
    pass


def _clean(v, label, max_len):
    v = (v or "").strip()
    if len(v) > max_len:
        raise EvidenceError(f"{label} is too long (maximum {max_len} characters).")
    return v or None


def _check_url(url: str | None) -> str | None:
    if not url:
        return None
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise EvidenceError("Give a full web address beginning with http:// or https://")
    return url


def add_evidence(actor, assessment_id: int, item_id: str, evidence_type: str,
                 title: str | None = None, issuer: str | None = None,
                 instrument_date: date | None = None, url: str | None = None,
                 page_clause: str | None = None, excerpt: str | None = None,
                 row_key: str = "", upload: tuple[bytes, str] | None = None,
                 settings: config.Settings | None = None) -> int:
    settings = settings or config.get_settings()
    item = Q.get().items.get(item_id)
    if item is None:
        raise EvidenceError("Unknown question.")
    if evidence_type not in EVIDENCE_TYPES:
        raise EvidenceError("Choose an evidence type.")
    title = _clean(title, "Title", 500)
    issuer = _clean(issuer, "Issuing authority", 300)
    page_clause = _clean(page_clause, "Page/clause", 200)
    excerpt = _clean(excerpt, "Excerpt", EXCERPT_MAX)
    url = _check_url(_clean(url, "URL", 1000))
    # one day of leeway: "today" in India can be tomorrow in UTC until 05:30 IST
    if instrument_date and instrument_date > utctoday() + timedelta(days=1):
        raise EvidenceError("The instrument date cannot be in the future.")
    checked = None
    if upload is not None:
        data, filename = upload
        checked = storage.check_upload(data, filename, settings.max_upload_mb)
    if evidence_type == "Uploaded document" and checked is None:
        raise EvidenceError("Attach the document for 'Uploaded document'.")
    if evidence_type != "Self-declared" and not (url or checked):
        raise EvidenceError("Add a web address or upload the document, or choose "
                            "'Self-declared'.")
    status = "self_declared" if evidence_type == "Self-declared" else "documented_unverified"
    confidence = "L" if status == "self_declared" else "M"

    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise EvidenceError("Assessment not found.")
        authz.require(actor, "evidence.upload", a.state_code)
        key = None
        if checked is not None:
            key = storage.object_key(assessment_id, checked.sha256)
            storage.store(settings).put(key, checked.data, checked.mime)
        resp = s.scalars(select(Response).where(
            Response.assessment_id == assessment_id, Response.item_id == item_id,
            Response.row_key == row_key, Response.respondent_id == actor.user_id)).first()
        ev = Evidence(
            assessment_id=assessment_id, response_id=resp.id if resp else None,
            item_id=item_id, row_key=row_key, evidence_type=evidence_type,
            instrument_title=title, issuer=issuer, instrument_date=instrument_date, url=url,
            file_key=key, file_sha256=checked.sha256 if checked else None,
            mime=checked.mime if checked else None, size_bytes=checked.size if checked else None,
            page_clause=page_clause, excerpt=excerpt, status=status, confidence=confidence,
            submitted_by=actor.user_id,
            review_by=utctoday() + timedelta(days=REVIEW_PERIOD_DAYS))
        s.add(ev)
        s.flush()
        audit.record(s, actor.user_id, "add", "evidence", ev.id,
                     field=f"{item_id}{'/' + row_key if row_key else ''}",
                     new={"type": evidence_type, "status": status, "sha256": ev.file_sha256})
        eid, state_code = ev.id, a.state_code
    telemetry.log_event(actor, "evidence_uploaded", "evidence", eid, state_code,
                        meta={"item": item_id, "file": checked is not None})
    _recheck(actor, assessment_id, f"Evidence added ({item_id})")
    return eid


def _recheck(actor, assessment_id: int, reason: str) -> None:
    from services import workflow
    workflow.recheck(actor, assessment_id, reason)


def _as_dict(e: Evidence) -> dict:
    return {"id": e.id, "item_id": e.item_id, "row_key": e.row_key,
            "evidence_type": e.evidence_type, "title": e.instrument_title, "issuer": e.issuer,
            "date": e.instrument_date, "url": e.url, "has_file": bool(e.file_key),
            "sha256": e.file_sha256, "mime": e.mime, "size_bytes": e.size_bytes,
            "page_clause": e.page_clause, "excerpt": e.excerpt, "status": e.status,
            "confidence": e.confidence, "submitted_by": e.submitted_by,
            "submitted_at": e.submitted_at, "verified_by": e.verified_by,
            "verified_at": e.verified_at, "return_note": e.return_note,
            "returned_by": e.returned_by, "returned_at": e.returned_at,
            "review_by": e.review_by}


def list_evidence(actor, assessment_id: int, item_id: str | None = None) -> list[dict]:
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise EvidenceError("Assessment not found.")
        authz.require(actor, "assessment.read", a.state_code)
    return evidence_rows(assessment_id, item_id)


def evidence_rows(assessment_id: int, item_id: str | None = None) -> list[dict]:
    """Internal (no authorisation): callers must have authorised the read already."""
    with session_scope() as s:
        q = select(Evidence).where(Evidence.assessment_id == assessment_id)
        if item_id:
            q = q.where(Evidence.item_id == item_id)
        rows = [_as_dict(e) for e in s.scalars(q.order_by(Evidence.id)).all()]
    from services.assessments import disputed_items
    disputed = disputed_items(assessment_id)
    for r in rows:
        r["effective_status"] = effective_status(r, disputed=(r["item_id"], r["row_key"])
                                                 in disputed)
    return rows


def open_file(actor, evidence_id: int, settings: config.Settings | None = None) -> dict:
    """Authorise, then return a short-lived signed URL (production) or the bytes (local)."""
    settings = settings or config.get_settings()
    with session_scope() as s:
        e = s.get(Evidence, evidence_id)
        if e is None or not e.file_key:
            raise EvidenceError("No file is attached to this evidence.")
        a = s.get(Assessment, e.assessment_id)
        authz.require(actor, "evidence.download", a.state_code)
        key, mime, sha = e.file_key, e.mime, e.file_sha256
    st = storage.store(settings)
    url = st.signed_url(key)
    kind = storage.ALLOWED.get(mime, "file")
    name = f"evidence_{evidence_id}_{sha[:8]}{storage.EXT_FOR.get(kind, '')}"
    if url:
        return {"url": url, "expires_in": storage.SIGNED_URL_SECONDS, "name": name, "mime": mime}
    return {"data": st.get(key), "name": name, "mime": mime}


# ---------------------------------------------------------------------------
# WS-F: verification, return, expiry
# ---------------------------------------------------------------------------
PRIMARY_TYPES = frozenset({"Act", "Rules", "Gazette notification", "Government Order"})
QUALITY_WEIGHTS = {"verified": 1.0, "documented_unverified": 0.75, "self_declared": 0.4}
QUEUE_STATUSES = ("documented_unverified", "self_declared")


def confidence_for(evidence_type: str) -> str:
    """Verified primary instruments are H; official web pages and other records M."""
    return "H" if evidence_type in PRIMARY_TYPES else "M"


def effective_status(e: dict, today: date | None = None, disputed: bool = False) -> str:
    """Status used everywhere else: returned and expired are computed, not stored."""
    today = today or utctoday()
    if e.get("returned_at"):
        return "returned"
    if disputed:
        return "disputed"
    if e["status"] in QUALITY_WEIGHTS and e.get("review_by") and e["review_by"] < today:
        return "expired"
    return e["status"]


def quality_weight(status: str | None) -> float:
    """Evidence-quality weight: verified 1, documented 0.75, self-declared 0.4, else 0."""
    return QUALITY_WEIGHTS.get(status or "", 0.0)


def _load(s, evidence_id: int):
    e = s.get(Evidence, evidence_id)
    if e is None:
        raise EvidenceError("Evidence not found.")
    a = s.get(Assessment, e.assessment_id)
    return e, a


def verify(actor, evidence_id: int, review_by: date | None = None) -> dict:
    """The reviewer opened the locator and confirmed the excerpt supports the answer."""
    with session_scope() as s:
        e, a = _load(s, evidence_id)
        authz.require(actor, "evidence.verify", a.state_code)
        if e.submitted_by == actor.user_id:
            raise authz.PermissionDenied("You cannot verify evidence you submitted.")
        if e.returned_at:
            raise EvidenceError("This evidence was returned; the State adds new evidence.")
        if e.status not in QUEUE_STATUSES:
            raise EvidenceError("Only unverified evidence can be verified.")
        if not (e.url or e.file_key):
            raise EvidenceError("Self-declared evidence has no document or link to check. "
                                "Return it to ask for one, or leave it as self-declared.")
        if review_by is not None and review_by <= utctoday():
            raise EvidenceError("The review date must be in the future.")
        old = {"status": e.status, "confidence": e.confidence}
        e.status, e.confidence = "verified", confidence_for(e.evidence_type)
        e.verified_by, e.verified_at = actor.user_id, utcnow()
        e.review_by = review_by or utctoday() + timedelta(days=REVIEW_PERIOD_DAYS)
        audit.record(s, actor.user_id, "verify", "evidence", e.id, field="status", old=old,
                     new={"status": e.status, "confidence": e.confidence})
        result, state_code, item_id, aid = _as_dict(e), a.state_code, e.item_id, a.id
    telemetry.log_event(actor, "evidence_verified", "evidence", evidence_id, state_code,
                        meta={"item": item_id, "confidence": result["confidence"]})
    _recheck(actor, aid, f"Evidence verified ({item_id})")
    return result


def return_evidence(actor, evidence_id: int, note: str) -> dict:
    note = _clean(note, "Note", 1000)
    if not note:
        raise EvidenceError("Say what is missing or wrong, so the State can correct it.")
    with session_scope() as s:
        e, a = _load(s, evidence_id)
        authz.require(actor, "evidence.verify", a.state_code)
        if e.submitted_by == actor.user_id:
            raise authz.PermissionDenied("You cannot review evidence you submitted.")
        if e.returned_at:
            raise EvidenceError("This evidence has already been returned.")
        e.return_note, e.returned_by, e.returned_at = note, actor.user_id, utcnow()
        audit.record(s, actor.user_id, "return", "evidence", e.id, field="return_note",
                     new={"note": note})
        result, state_code, item_id, aid = _as_dict(e), a.state_code, e.item_id, a.id
    telemetry.log_event(actor, "evidence_returned", "evidence", evidence_id, state_code,
                        meta={"item": item_id})
    _recheck(actor, aid, f"Evidence returned ({item_id})")
    return result


def reset_verification(s, assessment_id: int, item_id: str, row_key: str,
                       respondent_id: str, actor_id: str) -> int:
    """When an answer changes, verification of the old answer no longer holds."""
    rows = s.scalars(select(Evidence).where(
        Evidence.assessment_id == assessment_id, Evidence.item_id == item_id,
        Evidence.row_key == row_key, Evidence.submitted_by == respondent_id,
        Evidence.status == "verified")).all()
    for e in rows:
        e.status, e.confidence = "documented_unverified", "M"
        e.verified_by, e.verified_at = None, None
        audit.record(s, actor_id, "unverify", "evidence", e.id, field="status",
                     old={"status": "verified"},
                     new={"status": "documented_unverified", "reason": "answer changed"})
    return len(rows)


def review_queue(actor, assessment_id: int | None = None) -> list[dict]:
    """Evidence awaiting a reviewer in the actor's States (oldest first)."""
    authz.require(actor, "evidence.verify")  # role check; States are filtered below
    q = Q.get()
    with session_scope() as s:
        stmt = select(Evidence, Assessment).join(Assessment,
                                                 Assessment.id == Evidence.assessment_id) \
            .where(Evidence.status.in_(QUEUE_STATUSES), Evidence.returned_at.is_(None))
        if assessment_id is not None:
            stmt = stmt.where(Evidence.assessment_id == assessment_id)
        out = []
        for e, a in s.execute(stmt.order_by(Evidence.submitted_at)).all():
            if not authz.allowed(actor, "evidence.verify", a.state_code):
                continue
            d = _as_dict(e)
            d.update(state_code=a.state_code, assessment_id=a.id,
                     item_text=q.items[e.item_id].text if e.item_id in q.items else "",
                     effective_status=effective_status(d),
                     own=e.submitted_by == actor.user_id)
            out.append(d)
    return out


def due_for_refresh(actor, assessment_id: int, today: date | None = None) -> list[dict]:
    """Verified/documented evidence whose review date has passed (weighs 0 until renewed)."""
    return [e for e in list_evidence(actor, assessment_id)
            if effective_status(e, today) == "expired"]
