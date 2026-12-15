"""Evidence records attached to answers (WS-E: capture and upload; WS-F adds review)."""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlparse

from sqlalchemy import select

import config
from core import questionnaire as Q
from core import storage
from core.database import session_scope
from core.models import Assessment, Evidence, Response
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
    if instrument_date and instrument_date > date.today():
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
            review_by=date.today() + timedelta(days=REVIEW_PERIOD_DAYS))
        s.add(ev)
        s.flush()
        audit.record(s, actor.user_id, "add", "evidence", ev.id,
                     field=f"{item_id}{'/' + row_key if row_key else ''}",
                     new={"type": evidence_type, "status": status, "sha256": ev.file_sha256})
        eid, state_code = ev.id, a.state_code
    telemetry.log_event(actor, "evidence_uploaded", "evidence", eid, state_code,
                        meta={"item": item_id, "file": checked is not None})
    return eid


def _as_dict(e: Evidence) -> dict:
    return {"id": e.id, "item_id": e.item_id, "row_key": e.row_key,
            "evidence_type": e.evidence_type, "title": e.instrument_title, "issuer": e.issuer,
            "date": e.instrument_date, "url": e.url, "has_file": bool(e.file_key),
            "sha256": e.file_sha256, "mime": e.mime, "size_bytes": e.size_bytes,
            "page_clause": e.page_clause, "excerpt": e.excerpt, "status": e.status,
            "confidence": e.confidence, "submitted_by": e.submitted_by,
            "submitted_at": e.submitted_at, "verified_by": e.verified_by,
            "verified_at": e.verified_at, "return_note": e.return_note,
            "review_by": e.review_by}


def list_evidence(actor, assessment_id: int, item_id: str | None = None) -> list[dict]:
    with session_scope() as s:
        a = s.get(Assessment, assessment_id)
        if a is None:
            raise EvidenceError("Assessment not found.")
        authz.require(actor, "assessment.read", a.state_code)
        q = select(Evidence).where(Evidence.assessment_id == assessment_id)
        if item_id:
            q = q.where(Evidence.item_id == item_id)
        return [_as_dict(e) for e in s.scalars(q.order_by(Evidence.id)).all()]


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
