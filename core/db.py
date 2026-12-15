"""Compatibility layer over core.database for the v1 pages still in use.

State-attribute overrides stay. The v1 self-assessment functions use the temporary
``legacy_v1_assessments`` table and are removed when the v1 pages are retired.
"""
from datetime import timezone

from sqlalchemy import func, select

from core.database import session_scope
from core.models import LegacyV1Assessment, StateAttribute, utcnow


def init_db():
    """No-op: the schema is created by migrations (core.database.migrate)."""
    return None


def _as_dict(row):
    d = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    ts = d.get("created_at")
    if ts is not None:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        d["created_at"] = ts.isoformat()
    return d


def save_assessment(state_code, state_name, composite, tier, dim_scores, responses, created_by):
    ts = utcnow()
    with session_scope() as s:
        s.add(LegacyV1Assessment(state_code=state_code, state_name=state_name,
                                 composite_score=composite, tier=tier,
                                 dimension_scores=dim_scores, responses=responses,
                                 created_by=created_by or "anonymous", created_at=ts))
    return ts.isoformat()


def latest_assessment(state_code):
    with session_scope() as s:
        row = s.scalars(select(LegacyV1Assessment)
                        .where(LegacyV1Assessment.state_code == state_code)
                        .order_by(LegacyV1Assessment.created_at.desc(),
                                  LegacyV1Assessment.id.desc())).first()
        return _as_dict(row) if row else None


def assessed_states():
    """Latest v1 assessment per State/UT, highest composite first."""
    with session_scope() as s:
        latest = (select(LegacyV1Assessment.state_code,
                         func.max(LegacyV1Assessment.id).label("mx"))
                  .group_by(LegacyV1Assessment.state_code).subquery())
        rows = s.scalars(select(LegacyV1Assessment)
                         .join(latest, LegacyV1Assessment.id == latest.c.mx)
                         .order_by(LegacyV1Assessment.composite_score.desc())).all()
        return [_as_dict(r) for r in rows]


def set_state_attributes(state_code, economy_type, priorities, updated_by):
    with session_scope() as s:
        row = s.get(StateAttribute, state_code) or StateAttribute(state_code=state_code)
        row.economy_type = economy_type
        row.development_priorities = priorities
        row.updated_by = updated_by or "anonymous"
        row.updated_at = utcnow()
        s.add(row)


def get_state_attributes(state_code):
    with session_scope() as s:
        row = s.get(StateAttribute, state_code)
        if not row:
            return None
        return {"state_code": row.state_code, "economy_type": row.economy_type,
                "development_priorities": row.development_priorities,
                "updated_by": row.updated_by, "updated_at": row.updated_at}
