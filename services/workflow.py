"""Review workflow (WS-L builds on this). Confirmed versions are immutable; when a
relevant input changes, the confirmation is invalidated and must be repeated."""
from __future__ import annotations

from sqlalchemy import select

from core.models import AssessmentVersion, utcnow
from services import audit


def invalidate(s, assessment_id: int, reason: str, actor_id: str | None = None) -> int:
    """Mark every still-valid confirmed version of the assessment as invalidated."""
    rows = s.scalars(select(AssessmentVersion).where(
        AssessmentVersion.assessment_id == assessment_id,
        AssessmentVersion.confirmed_at.is_not(None),
        AssessmentVersion.invalidated_at.is_(None))).all()
    for v in rows:
        v.invalidated_at, v.invalidated_reason = utcnow(), reason[:300]
        audit.record(s, actor_id, "invalidate", "assessment_version", v.id,
                     new={"reason": reason[:300]})
    return len(rows)
