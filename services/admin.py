"""Admin dashboard queries and privacy actions (all require an admin actor)."""
from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, update

import config
from core import database
from core.database import session_scope
from core.models import (
    AdminAuditLog,
    BackupLog,
    Evidence,
    Export,
    LlmCall,
    SessionLog,
    UsageEvent,
    User,
    utcnow,
)
from services import authz, telemetry

DB_LIMIT_BYTES = 500 * 1024 * 1024        # Supabase Free: 500 MB database
STORAGE_LIMIT_BYTES = 1024 * 1024 * 1024  # Supabase Free: 1 GB file storage
WARN_AT, ALERT_AT = 0.70, 0.90
BACKUP_REMINDER_DAYS = 7

EVENT_COLUMNS = ["at", "event", "state_code", "role", "organisation", "purpose", "user_id",
                 "entity_type", "entity_id", "ip_truncated", "user_agent"]


@dataclass
class EventFilter:
    start: date | None = None
    end: date | None = None
    state_code: str | None = None
    organisation: str | None = None
    role: str | None = None
    purpose: str | None = None
    event: str | None = None


def _day_start(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=utcnow().tzinfo)


def events(actor, f: EventFilter | None = None, limit: int = 5000) -> list[dict]:
    authz.require(actor, "telemetry.view")
    f = f or EventFilter()
    q = select(UsageEvent)
    if f.start:
        q = q.where(UsageEvent.at >= _day_start(f.start))
    if f.end:
        q = q.where(UsageEvent.at < _day_start(f.end) + timedelta(days=1))
    for col, val in (("state_code", f.state_code), ("organisation", f.organisation),
                     ("role", f.role), ("purpose", f.purpose), ("event", f.event)):
        if val:
            q = q.where(getattr(UsageEvent, col) == val)
    q = q.order_by(UsageEvent.at.desc()).limit(limit)
    with session_scope() as s:
        return [{c: getattr(r, c) for c in EVENT_COLUMNS} for r in s.scalars(q).all()]


def events_csv(actor, f: EventFilter | None = None) -> bytes:
    rows = events(actor, f)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=EVENT_COLUMNS)
    w.writeheader()
    for r in rows:
        w.writerow({k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()})
    return buf.getvalue().encode("utf-8")


def summary(actor, f: EventFilter | None = None) -> dict:
    """Users by State, active users per ISO week, exports per State, purposes."""
    authz.require(actor, "telemetry.view")
    rows = events(actor, f, limit=100_000)
    weekly: dict[str, set] = {}
    for r in rows:
        if r["user_id"]:
            y, w, _ = r["at"].isocalendar()
            weekly.setdefault(f"{y}-W{w:02d}", set()).add(r["user_id"])
    with session_scope() as s:
        users = s.scalars(select(User).where(User.anonymised_at.is_(None))).all()
        by_state = Counter((u.state_code or "Takshashila / Other") for u in users
                           if u.status == "approved")
        by_status = Counter(u.status for u in users)
    return {
        "users_by_state": dict(sorted(by_state.items())),
        "users_by_status": dict(by_status),
        "active_users_per_week": {k: len(v) for k, v in sorted(weekly.items())},
        "exports_per_state": dict(Counter(r["state_code"] or "—" for r in rows
                                          if r["event"] == "deliverable_exported")),
        "purposes": dict(Counter(r["purpose"] for r in rows
                                 if r["event"] == "login" and r["purpose"])),
        "events": dict(Counter(r["event"] for r in rows)),
    }


def _level(used: int, limit: int) -> str:
    share = used / limit if limit else 0
    return "alert" if share >= ALERT_AT else "warning" if share >= WARN_AT else "ok"


def database_usage(actor) -> dict:
    authz.require(actor, "telemetry.view")
    eng = database.engine()
    if eng.dialect.name == "postgresql":
        with eng.connect() as conn:
            used = int(conn.execute(select(func.pg_database_size(func.current_database())))
                       .scalar())
    else:
        path = eng.url.database
        used = Path(path).stat().st_size if path and Path(path).exists() else 0
    return {"used_bytes": used, "limit_bytes": DB_LIMIT_BYTES,
            "share": used / DB_LIMIT_BYTES, "level": _level(used, DB_LIMIT_BYTES)}


def storage_usage(actor) -> dict:
    """Sum of stored evidence file sizes (one object per distinct SHA-256 key)."""
    authz.require(actor, "telemetry.view")
    with session_scope() as s:
        rows = s.execute(select(Evidence.file_key, func.max(Evidence.size_bytes))
                         .where(Evidence.file_key.is_not(None))
                         .group_by(Evidence.file_key)).all()
    used = sum(int(size or 0) for _, size in rows)
    return {"used_bytes": used, "objects": len(rows), "limit_bytes": STORAGE_LIMIT_BYTES,
            "share": used / STORAGE_LIMIT_BYTES, "level": _level(used, STORAGE_LIMIT_BYTES)}


def llm_budget_today(actor, settings: config.Settings | None = None) -> dict:
    authz.require(actor, "budget.view")
    settings = settings or config.get_settings()
    start = _day_start(utcnow().date())
    with session_scope() as s:
        used = s.scalar(select(func.count()).select_from(LlmCall).where(
            LlmCall.at >= start, LlmCall.counted.is_(True))) or 0
    return {"used": used, "budget": settings.llm_daily_request_budget,
            "remaining": max(settings.llm_daily_request_budget - used, 0),
            "enabled": settings.llm_enabled}


def last_backup(actor) -> dict:
    authz.require(actor, "backup.run")
    with session_scope() as s:
        at = s.scalar(select(func.max(BackupLog.created_at)))
    if at is not None and at.tzinfo is None:
        at = at.replace(tzinfo=utcnow().tzinfo)
    overdue = at is None or utcnow() - at > timedelta(days=BACKUP_REMINDER_DAYS)
    return {"last_backup_at": at, "reminder": overdue}


def exports_count(actor) -> int:
    authz.require(actor, "telemetry.view")
    with session_scope() as s:
        return s.scalar(select(func.count()).select_from(Export)) or 0


# ---------------------------------------------------------------------------
# Privacy actions
# ---------------------------------------------------------------------------
def anonymise_user(actor, user_id: str) -> None:
    """Delete a user's personal data on request: identity fields cleared, telemetry
    detached (IP and user-agent removed). Assessment content keeps an opaque id."""
    authz.require(actor, "users.manage")
    if user_id == actor.user_id:
        raise ValueError("An administrator cannot anonymise their own account.")
    with session_scope() as s:
        acting = s.get(User, actor.user_id)
        if acting is None or acting.role != "admin" or acting.status != "approved":
            raise authz.PermissionDenied("You do not have permission to do this.")
        user = s.get(User, user_id)
        if user is None:
            raise ValueError("User not found.")
        old_role, old_status = user.role, user.status
        old_scope = {"state_code": user.state_code, "scope_states": sorted(user.scope_states or [])}
        for field_name in ("email", "full_name", "designation", "organisation", "department",
                           "purpose_other"):
            setattr(user, field_name, None)
        user.full_name = "Deleted user"
        user.status, user.anonymised_at = "suspended", utcnow()
        s.add(AdminAuditLog(actor_id=actor.user_id, target_user_id=user_id, action="anonymise",
                            old_role=old_role, new_role=user.role, old_status=old_status,
                            new_status=user.status, old_scope=old_scope, new_scope=old_scope))
        s.execute(update(UsageEvent).where(UsageEvent.user_id == user_id)
                  .values(user_id=None, organisation=None, ip_truncated=None, user_agent=None))
        s.execute(update(SessionLog).where(SessionLog.user_id == user_id)
                  .values(ip_truncated=None, user_agent=None))
    telemetry.log_event(actor, "user_anonymised", entity_type="user", entity_id="redacted")


def purge_telemetry(actor, settings: config.Settings | None = None) -> dict:
    authz.require(actor, "users.manage")
    settings = settings or config.get_settings()
    result = telemetry.purge_older_than(settings.telemetry_retention_days)
    telemetry.log_event(actor, "telemetry_purged", meta={k: v for k, v in result.items()})
    return result
