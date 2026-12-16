"""Append-only audit trail for assessment content (never users' personal data)."""
from __future__ import annotations

from typing import Any

from core.models import AuditLog


def record(session, actor_id: str | None, action: str, entity: str, entity_id: Any,
           field: str | None = None, old: Any = None, new: Any = None) -> None:
    """Add an audit row inside the caller's transaction."""
    session.add(AuditLog(actor_id=actor_id, action=action[:48], entity=entity[:48],
                         entity_id=None if entity_id is None else str(entity_id)[:64],
                         field=field, old=old, new=new))
