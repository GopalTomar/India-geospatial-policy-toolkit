"""Usage tracking: who (authenticated user), for what (declared + per-session purpose),
from where (declared organisation/State; truncated client IP and user-agent when
the platform exposes them, else NULL). Never stores answer text; no geolocation.
"""
from __future__ import annotations

import dataclasses
import ipaddress
from datetime import timedelta

from sqlalchemy import delete

from core.database import session_scope
from core.models import SessionLog, UsageEvent, utcnow

EVENTS = frozenset({
    "login", "logout", "onboarding_submitted", "access_approved", "access_rejected",
    "user_suspended", "user_reactivated", "user_role_changed",
    "user_scope_changed", "user_anonymised", "telemetry_purged",
    "assessment_created", "item_answered", "evidence_uploaded", "evidence_verified",
    "evidence_returned", "dispute_resolved", "gap_selection_changed", "legal_status_set",
    "preview_opened",
    "version_confirmed", "confirmation_invalidated", "deliverable_exported",
    "copilot_query", "llm_polish", "backup_downloaded",
})

# meta may carry ids, counts and flags only — never free text or answers.
_FORBIDDEN_META = {"text", "answer", "value", "values", "query", "prompt", "output", "body",
                   "excerpt", "justification", "email", "name"}
_MAX_META_STR = 64


class TelemetryError(ValueError):
    pass


def truncate_ip(ip: str | None) -> str | None:
    """IPv4 → last octet zeroed; IPv6 → /48. Invalid/absent → None."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip.strip())
    except ValueError:
        return None
    if addr.version == 4:
        return str(ipaddress.ip_network(f"{addr}/24", strict=False).network_address)
    return str(ipaddress.ip_network(f"{addr}/48", strict=False).network_address)


def client_ip(headers: dict | None, fallback: str | None = None) -> str | None:
    """First X-Forwarded-For value, else the platform-reported address."""
    if headers:
        for key, value in headers.items():
            if key.lower() == "x-forwarded-for" and value:
                return value.split(",")[0].strip() or fallback
    return fallback


def request_meta() -> dict:
    """Truncated IP and user-agent from the current Streamlit request, if exposed."""
    headers, ip = None, None
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is None:  # not inside a Streamlit run (tests, scripts)
            return {"ip_truncated": None, "user_agent": None}
        headers = dict(st.context.headers or {})
        ip = getattr(st.context, "ip_address", None)
    except Exception:  # noqa: BLE001 — request metadata is best-effort; NULL when absent
        headers, ip = None, None
    ua = None
    if headers:
        ua = next((v for k, v in headers.items() if k.lower() == "user-agent"), None)
    return {"ip_truncated": truncate_ip(client_ip(headers, ip)),
            "user_agent": (ua or None) and ua[:300]}


def _clean_meta(meta: dict | None) -> dict:
    out = {}
    for key, value in (meta or {}).items():
        if key.lower() in _FORBIDDEN_META:
            raise TelemetryError(f"Telemetry may not record '{key}'.")
        if isinstance(value, str):
            if len(value) > _MAX_META_STR:
                raise TelemetryError(f"Telemetry value for '{key}' is too long.")
        elif not (value is None or isinstance(value, (bool, int, float))):
            raise TelemetryError(f"Telemetry value for '{key}' must be a scalar.")
        out[key] = value
    return out


def log_event(actor, event: str, entity_type: str | None = None, entity_id=None,
              state_code: str | None = None, meta: dict | None = None,
              request: dict | None = None) -> int:
    if event not in EVENTS:
        raise TelemetryError(f"Unknown telemetry event: {event}")
    request = request if request is not None else request_meta()
    row = UsageEvent(
        event=event,
        user_id=getattr(actor, "user_id", None),
        session_id=getattr(actor, "session_id", None),
        role=getattr(actor, "role", None),
        organisation=getattr(actor, "organisation", None),
        purpose=getattr(actor, "purpose", None),
        state_code=state_code,
        entity_type=entity_type,
        entity_id=None if entity_id is None else str(entity_id),
        ip_truncated=request.get("ip_truncated"),
        user_agent=request.get("user_agent"),
        meta=_clean_meta(meta),
    )
    with session_scope() as s:
        s.add(row)
        s.flush()
        return row.id


def start_session(user, purpose: str, request: dict | None = None) -> int:
    request = request or {}
    with session_scope() as s:
        row = SessionLog(user_id=user.id, purpose_confirmed=purpose,
                         ip_truncated=request.get("ip_truncated"),
                         user_agent=request.get("user_agent"))
        s.add(row)
        s.flush()
        sid = row.id
    from services import users

    actor = users.actor_for(user, sid)
    actor = dataclasses.replace(actor, purpose=purpose)
    log_event(actor, "login", meta={"purpose": purpose[:64]}, request=request)
    users.touch(user.id)
    return sid


def end_session(session_id: int | None, reason: str = "logout") -> None:
    if not session_id:
        return
    with session_scope() as s:
        row = s.get(SessionLog, session_id)
        if row is None or row.ended_at is not None:
            return
        row.ended_at, row.end_reason = utcnow(), reason[:32]
        user_id = row.user_id
    with session_scope() as s:
        s.add(UsageEvent(event="logout", user_id=user_id, session_id=session_id,
                         meta={"reason": reason[:32]}))


def purge_older_than(days: int) -> dict:
    """Delete telemetry older than the retention period (admin action / maintenance)."""
    cutoff = utcnow() - timedelta(days=days)
    with session_scope() as s:
        ev = s.execute(delete(UsageEvent).where(UsageEvent.at < cutoff)).rowcount
        se = s.execute(delete(SessionLog).where(SessionLog.started_at < cutoff)).rowcount
    return {"usage_events": ev or 0, "sessions_log": se or 0}
