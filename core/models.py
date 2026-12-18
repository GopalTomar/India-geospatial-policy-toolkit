"""SQLAlchemy 2.x data model (same schema on SQLite locally and Supabase Postgres).

Rules: UTC timestamps; no file blobs (evidence files live in Storage, only the
key and SHA-256 are kept); small JSON columns; telemetry never stores answer text.
Schema changes go through Alembic migrations, never DDL at page load.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

_clock = None  # set only by reproducible sample/golden runs (set_clock)


def utcnow() -> datetime:
    return _clock() if _clock is not None else datetime.now(UTC)


def utctoday() -> date:
    """Today's date in UTC (follows set_clock)."""
    return utcnow().date()


def set_clock(fn) -> None:
    """Use `fn()` instead of the wall clock for every timestamp (None restores it)."""
    global _clock
    _clock = fn


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {dict[str, Any]: JSON, list[Any]: JSON}


def _ts(nullable=False, default=True):
    return mapped_column(DateTime(timezone=True), nullable=nullable,
                         default=utcnow if default else None)


# ---------------------------------------------------------------------------
# People, access and telemetry
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # Supabase auth user id
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    full_name: Mapped[str | None] = mapped_column(String(200))
    designation: Mapped[str | None] = mapped_column(String(200))
    organisation: Mapped[str | None] = mapped_column(String(200))
    department: Mapped[str | None] = mapped_column(String(200))
    state_code: Mapped[str | None] = mapped_column(String(16), index=True)
    role: Mapped[str | None] = mapped_column(String(32))
    requested_role: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    scope_states: Mapped[list[Any]] = mapped_column(JSON, default=list)
    purpose: Mapped[str | None] = mapped_column(String(64))
    purpose_other: Mapped[str | None] = mapped_column(String(300))
    privacy_version: Mapped[str | None] = mapped_column(String(64))
    privacy_accepted_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    approved_by: Mapped[str | None] = mapped_column(String(64))
    approved_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    last_seen_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    anonymised_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    created_at: Mapped[datetime] = _ts()


class AccessRequest(Base):
    __tablename__ = "access_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    requested_role: Mapped[str] = mapped_column(String(32))
    state_code: Mapped[str | None] = mapped_column(String(16))
    purpose: Mapped[str | None] = mapped_column(String(64))
    purpose_other: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = _ts()


class SessionLog(Base):
    __tablename__ = "sessions_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    started_at: Mapped[datetime] = _ts()
    ended_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    end_reason: Mapped[str | None] = mapped_column(String(32))
    purpose_confirmed: Mapped[str | None] = mapped_column(String(64))
    ip_truncated: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


class UsageEvent(Base):
    __tablename__ = "usage_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = _ts()
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    session_id: Mapped[int | None] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(48))
    state_code: Mapped[str | None] = mapped_column(String(16))
    role: Mapped[str | None] = mapped_column(String(32))
    organisation: Mapped[str | None] = mapped_column(String(200))
    purpose: Mapped[str | None] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    ip_truncated: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    __table_args__ = (Index("ix_usage_events_at", "at"), Index("ix_usage_events_event", "event"),
                      Index("ix_usage_events_state", "state_code"),
                      Index("ix_usage_events_user", "user_id"))


class OtpRequest(Base):
    __tablename__ = "otp_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email_hash: Mapped[str] = mapped_column(String(64), index=True)
    requested_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Assessments, responses, evidence
# ---------------------------------------------------------------------------
class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state_code: Mapped[str] = mapped_column(String(16), index=True)
    title: Mapped[str | None] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(16), default="new")
    questionnaire_version: Mapped[str] = mapped_column(String(32))
    rubric_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="in_progress")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _ts()
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = _ts()


class AssessmentVersion(Base):
    """Confirmed versions are immutable; only invalidated_at/reason may be set later."""
    __tablename__ = "assessment_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    label: Mapped[str] = mapped_column(String(64))
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    confirmed_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    invalidated_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    invalidated_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "version_no"),)


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    assignee_user_id: Mapped[str | None] = mapped_column(String(64))
    department: Mapped[str | None] = mapped_column(String(200))
    assigned_by: Mapped[str | None] = mapped_column(String(64))
    assigned_at: Mapped[datetime] = _ts()


class Response(Base):
    """One respondent's answer to one item (or table row). Never overwritten by
    another respondent: conflicts become disputes."""
    __tablename__ = "responses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    respondent_id: Mapped[str] = mapped_column(String(64))
    department: Mapped[str | None] = mapped_column(String(200))
    answer_state: Mapped[str] = mapped_column(String(16))  # answered|do_not_know|not_applicable|skipped
    value: Mapped[Any] = mapped_column(JSON, nullable=True)
    text_note: Mapped[str | None] = mapped_column(Text)
    na_justification: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = _ts()
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "item_id", "row_key", "respondent_id",
                                       name="uq_response_respondent"),
                      Index("ix_responses_item", "assessment_id", "item_id"))


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    response_id: Mapped[int | None] = mapped_column(
        ForeignKey("responses.id", ondelete="SET NULL"), index=True)
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    evidence_type: Mapped[str] = mapped_column(String(48))
    instrument_title: Mapped[str | None] = mapped_column(String(500))
    issuer: Mapped[str | None] = mapped_column(String(300))
    instrument_date: Mapped[date | None] = mapped_column(Date)
    url: Mapped[str | None] = mapped_column(String(1000))
    file_key: Mapped[str | None] = mapped_column(String(300))
    file_sha256: Mapped[str | None] = mapped_column(String(64))
    mime: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    page_clause: Mapped[str | None] = mapped_column(String(200))
    excerpt: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(24), index=True)
    confidence: Mapped[str | None] = mapped_column(String(1))
    submitted_by: Mapped[str | None] = mapped_column(String(64))
    submitted_at: Mapped[datetime] = _ts()
    verified_by: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    return_note: Mapped[str | None] = mapped_column(String(1000))
    returned_by: Mapped[str | None] = mapped_column(String(64))
    returned_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    review_by: Mapped[date | None] = mapped_column(Date)


class Dispute(Base):
    __tablename__ = "disputes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    response_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="open")
    resolution_response_id: Mapped[int | None] = mapped_column(Integer)
    resolution_fingerprint: Mapped[str | None] = mapped_column(String(64))
    resolved_by: Mapped[str | None] = mapped_column(String(64))
    resolved_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    note: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = _ts()


# ---------------------------------------------------------------------------
# Reference library: sources and requirements (seeded from content/*.yaml)
# ---------------------------------------------------------------------------
class Source(Base):
    __tablename__ = "sources"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    issuer: Mapped[str | None] = mapped_column(String(300))
    issued: Mapped[str | None] = mapped_column(String(100))  # as printed; not parsed
    url: Mapped[str] = mapped_column(String(1000))
    binding_class: Mapped[str | None] = mapped_column(String(32))
    in_force: Mapped[bool | None] = mapped_column(Boolean)
    checked_on: Mapped[date] = mapped_column(Date)
    use: Mapped[str] = mapped_column(String(32), default="reference")
    notes: Mapped[str | None] = mapped_column(String(1000))


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("sources.id"), index=True)
    text: Mapped[str] = mapped_column(String(1000))
    binding: Mapped[bool] = mapped_column(Boolean, default=False)
    clause_ref: Mapped[str | None] = mapped_column(String(100))  # NULL until read from primary text
    tested_by: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Alignment(Base):
    __tablename__ = "alignment"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("requirements.id"))
    proposed_status: Mapped[str] = mapped_column(String(32))
    status: Mapped[str | None] = mapped_column(String(32))
    state_evidence_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    quoted_state_text: Mapped[str | None] = mapped_column(String(1000))
    quoted_national_text: Mapped[str | None] = mapped_column(String(1000))
    reason: Mapped[str | None] = mapped_column(String(1000))
    confirmed_by: Mapped[str | None] = mapped_column(String(64))
    confirmed_at: Mapped[datetime | None] = _ts(nullable=True, default=False)
    updated_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "requirement_id"),)


# ---------------------------------------------------------------------------
# Gaps (identification) and gap selections (representative decision) — separate
# ---------------------------------------------------------------------------
class Gap(Base):
    __tablename__ = "gaps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    gap_code: Mapped[str] = mapped_column(String(32))
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(24))
    severity: Mapped[str | None] = mapped_column(String(16))
    binding: Mapped[bool] = mapped_column(Boolean, default=False)
    requirement_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    computed_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "gap_code", "row_key"),)


class GapSelection(Base):
    __tablename__ = "gap_selections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    gap_code: Mapped[str] = mapped_column(String(32))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    selected: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str | None] = mapped_column(String(1000))
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "gap_code", "row_key"),)


class ClauseUse(Base):
    __tablename__ = "clause_uses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE"))
    clause_id: Mapped[str] = mapped_column(String(32))
    variant: Mapped[str | None] = mapped_column(String(32))
    slot_values: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    item_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = _ts()


class Action(Base):
    __tablename__ = "actions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE"))
    action_id: Mapped[str] = mapped_column(String(32))
    gap_code: Mapped[str | None] = mapped_column(String(32))
    phase: Mapped[str] = mapped_column(String(16))
    owner_type: Mapped[str] = mapped_column(String(200))
    depends_on: Mapped[list[Any]] = mapped_column(JSON, default=list)
    order_or_notification_may_be_required: Mapped[bool] = mapped_column(Boolean, default=False)
    relevant_authority_type: Mapped[str | None] = mapped_column(String(200))
    kpi_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Kpi(Base):
    __tablename__ = "kpis"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int | None] = mapped_column(
        ForeignKey("assessment_versions.id", ondelete="CASCADE"))
    kpi_id: Mapped[str] = mapped_column(String(32))
    action_id: Mapped[str | None] = mapped_column(String(32))
    definition: Mapped[str] = mapped_column(String(500))
    baseline_text: Mapped[str | None] = mapped_column(String(500))
    baseline_evidence_id: Mapped[int | None] = mapped_column(Integer)
    target: Mapped[str | None] = mapped_column(String(200))  # always NULL from the engine


class DataRequest(Base):
    __tablename__ = "data_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(8))
    row_key: Mapped[str] = mapped_column(String(80), default="")
    department: Mapped[str | None] = mapped_column(String(200))
    official_source: Mapped[str | None] = mapped_column(String(300))
    reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(16), default="open")
    fulfilled_evidence_id: Mapped[int | None] = mapped_column(Integer)
    requested_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "item_id", "row_key"),)


class ConsultationComment(Base):
    __tablename__ = "consultation_comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    target: Mapped[str | None] = mapped_column(String(48))  # clause or item id
    author_id: Mapped[str | None] = mapped_column(String(64))
    body: Mapped[str] = mapped_column(Text)
    response: Mapped[str | None] = mapped_column(Text)
    responded_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()


class Export(Base):
    __tablename__ = "exports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int | None] = mapped_column(Integer)
    deliverable: Mapped[str] = mapped_column(String(64))
    fmt: Mapped[str] = mapped_column(String(8))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()


class AuditLog(Base):
    """Append-only (UPDATE/DELETE blocked by a database trigger). Holds field names
    and values for assessment content only — never personal data of users."""
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = _ts()
    actor_id: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(48))
    entity: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    field: Mapped[str | None] = mapped_column(String(64))
    old: Mapped[Any] = mapped_column(JSON, nullable=True)
    new: Mapped[Any] = mapped_column(JSON, nullable=True)
    __table_args__ = (Index("ix_audit_entity", "entity", "entity_id"),)


class AdminAuditLog(Base):
    """Append-only record of administrator actions on user accounts (approve, reject,
    suspend, reactivate, role and State/UT changes). Holds opaque user ids, roles,
    statuses, State/UT codes and the administrator's stated reason; UPDATE and DELETE
    are blocked by a database trigger. Only administrators can read it."""
    __tablename__ = "admin_audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = _ts()
    actor_id: Mapped[str | None] = mapped_column(String(64), index=True)
    target_user_id: Mapped[str | None] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(32))
    old_role: Mapped[str | None] = mapped_column(String(32))
    new_role: Mapped[str | None] = mapped_column(String(32))
    old_status: Mapped[str | None] = mapped_column(String(16))
    new_status: Mapped[str | None] = mapped_column(String(16))
    old_scope: Mapped[Any] = mapped_column(JSON, nullable=True)
    new_scope: Mapped[Any] = mapped_column(JSON, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500))


# ---------------------------------------------------------------------------
# LLM accounting (no prompt or answer text) and cache
# ---------------------------------------------------------------------------
class LlmCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = _ts()
    user_id: Mapped[str | None] = mapped_column(String(64), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    model: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(24))
    counted: Mapped[bool] = mapped_column(Boolean, default=True)  # used a Groq request
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    input_hash: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (Index("ix_llm_calls_at", "at"),)


class PolishedSection(Base):
    """AI-polished wording a State user accepted for one policy section. It applies only
    while the section's template text is unchanged (source_hash)."""
    __tablename__ = "polished_sections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[int] = mapped_column(
        ForeignKey("assessments.id", ondelete="CASCADE"), index=True)
    section_number: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    paragraphs: Mapped[list[Any]] = mapped_column(JSON, default=list)
    model: Mapped[str | None] = mapped_column(String(100))
    accepted_by: Mapped[str | None] = mapped_column(String(64))
    accepted_at: Mapped[datetime] = _ts()
    __table_args__ = (UniqueConstraint("assessment_id", "section_number"),)


class LlmCache(Base):
    __tablename__ = "llm_cache"
    input_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(100))
    output: Mapped[str] = mapped_column(Text)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _ts()


class BackupLog(Base):
    __tablename__ = "backups_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts()
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    table_counts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class StateAttribute(Base):
    """User-set overrides for the State context page (kept from v1)."""
    __tablename__ = "state_attributes"
    state_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    economy_type: Mapped[str | None] = mapped_column(String(100))
    development_priorities: Mapped[str | None] = mapped_column(String(1000))
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = _ts()


APPEND_ONLY_TABLES = ("audit_log", "admin_audit_log")
