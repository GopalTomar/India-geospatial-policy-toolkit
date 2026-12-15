"""Users: onboarding, approval, suspension, and loading the signed-in actor."""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

import config
from core.database import session_scope
from core.models import AccessRequest, User, utcnow
from services import authz, states

PURPOSES = ("Drafting State policy", "Review of draft", "Research", "Training", "Other")
REQUESTABLE_ROLES = ("state_representative", "reviewer", "analyst", "viewer")
ROLE_LABELS = {
    "admin": "Administrator",
    "analyst": "Analyst",
    "state_representative": "State representative",
    "reviewer": "Reviewer",
    "viewer": "Viewer",
}


class ValidationError(Exception):
    """User-facing validation error."""


@dataclass
class OnboardingForm:
    full_name: str
    designation: str
    organisation: str
    department: str
    state_code: str  # a State/UT code or states.OTHER_CODE
    purpose: str
    purpose_other: str | None
    requested_role: str
    privacy_accepted: bool


def _clean(value, field, max_len=200, required=True):
    value = (value or "").strip()
    if required and not value:
        raise ValidationError(f"{field} is required.")
    if len(value) > max_len:
        raise ValidationError(f"{field} is too long (maximum {max_len} characters).")
    return value or None


def admin_emails(settings: config.Settings) -> set[str]:
    emails = set(settings.admin_emails)
    if settings.dev_bypass_active and not emails:
        emails.add("admin@example.org")  # fictional local admin
    return emails


def get_user(user_id: str) -> User | None:
    with session_scope() as s:
        return s.get(User, user_id)


def actor_for(user: User | None, session_id: int | None = None) -> authz.Actor | None:
    if user is None:
        return None
    return authz.Actor(
        user_id=user.id, role=user.role, status=user.status,
        state_codes=authz.scope_for(user.role, user.state_code, user.scope_states),
        email=user.email, organisation=user.organisation, purpose=user.purpose,
        session_id=session_id)


def submit_onboarding(user_id: str, email: str, form: OnboardingForm,
                      settings: config.Settings | None = None) -> User:
    """Create the user (pending) and an access request. Admin emails are approved."""
    settings = settings or config.get_settings()
    full_name = _clean(form.full_name, "Full name")
    designation = _clean(form.designation, "Designation")
    organisation = _clean(form.organisation, "Organisation")
    department = _clean(form.department, "Department", required=False)
    if form.purpose not in PURPOSES:
        raise ValidationError("Choose a purpose of use.")
    purpose_other = _clean(form.purpose_other, "Purpose (other)", 300,
                           required=form.purpose == "Other")
    if form.requested_role not in REQUESTABLE_ROLES:
        raise ValidationError("Choose a role to request.")
    state_code = form.state_code
    if state_code != states.OTHER_CODE and not states.is_valid_state(state_code, settings):
        raise ValidationError("Choose a State/UT, or 'Takshashila / Other'.")
    if form.requested_role == "state_representative" and state_code == states.OTHER_CODE:
        raise ValidationError("A State representative must choose their State/UT.")
    if not form.privacy_accepted:
        raise ValidationError("Please read and accept the privacy notice to continue.")
    if not settings.privacy_notice_version and settings.is_production:
        raise ValidationError("The privacy notice is not configured. Contact the administrator.")

    now = utcnow()
    is_admin = email.lower() in admin_emails(settings)
    with session_scope() as s:
        if s.get(User, user_id) is not None:
            raise ValidationError("You have already submitted your details.")
        user = User(
            id=user_id, email=email.lower(), full_name=full_name, designation=designation,
            organisation=organisation, department=department,
            state_code=None if state_code == states.OTHER_CODE else state_code,
            requested_role=form.requested_role, purpose=form.purpose,
            purpose_other=purpose_other,
            privacy_version=settings.privacy_notice_version or "local-draft",
            privacy_accepted_at=now, scope_states=[],
            role="admin" if is_admin else None,
            status="approved" if is_admin else "pending",
            approved_by="ADMIN_EMAILS" if is_admin else None,
            approved_at=now if is_admin else None)
        s.add(user)
        s.flush()
        s.add(AccessRequest(user_id=user_id, requested_role=form.requested_role,
                            state_code=user.state_code, purpose=form.purpose,
                            purpose_other=purpose_other,
                            status="approved" if is_admin else "pending",
                            decided_by="ADMIN_EMAILS" if is_admin else None,
                            decided_at=now if is_admin else None))
    return user


def pending_requests(actor: authz.Actor) -> list[dict]:
    authz.require(actor, "users.manage")
    with session_scope() as s:
        rows = s.execute(select(AccessRequest, User).join(User, User.id == AccessRequest.user_id)
                         .where(AccessRequest.status == "pending")
                         .order_by(AccessRequest.created_at)).all()
        return [{"request_id": r.id, "user_id": u.id, "full_name": u.full_name,
                 "email": u.email, "designation": u.designation,
                 "organisation": u.organisation, "department": u.department,
                 "state_code": u.state_code, "requested_role": r.requested_role,
                 "purpose": r.purpose, "purpose_other": r.purpose_other,
                 "created_at": r.created_at} for r, u in rows]


def list_users(actor: authz.Actor) -> list[User]:
    authz.require(actor, "users.manage")
    with session_scope() as s:
        return list(s.scalars(select(User).order_by(User.created_at)).all())


def decide(actor: authz.Actor, user_id: str, approve: bool, role: str | None = None,
           scope_states: list[str] | None = None, note: str | None = None) -> User:
    """Approve (with role and State scope) or reject a pending user."""
    authz.require(actor, "users.manage")
    with session_scope() as s:
        user = s.get(User, user_id)
        if user is None:
            raise ValidationError("User not found.")
        req = s.scalars(select(AccessRequest).where(AccessRequest.user_id == user_id,
                                                    AccessRequest.status == "pending")).first()
        now = utcnow()
        if approve:
            role = role or user.requested_role
            if role not in authz.ROLES:
                raise ValidationError("Choose a valid role.")
            if role == "state_representative" and not user.state_code:
                raise ValidationError("A State representative needs a State/UT.")
            scope = sorted(set(scope_states or []))
            if role in ("analyst", "reviewer", "viewer"):
                if not scope and user.state_code:
                    scope = [user.state_code]
                if not scope:
                    raise ValidationError("Assign at least one State/UT to this role.")
                for code in scope:
                    if not states.is_valid_state(code):
                        raise ValidationError(f"Unknown State/UT code: {code}")
            user.role, user.status, user.scope_states = role, "approved", scope
            user.approved_by, user.approved_at = actor.user_id, now
        else:
            user.status = "rejected"
        if req is not None:
            req.status = "approved" if approve else "rejected"
            req.decided_by, req.decided_at, req.note = actor.user_id, now, note
        s.add(user)
    _log(actor, "access_approved" if approve else "access_rejected", user)
    return user


def _log(actor, event, user):
    from services import telemetry

    telemetry.log_event(actor, event, entity_type="user", entity_id=user.id,
                        state_code=user.state_code, meta={"role": user.role})


def set_status(actor: authz.Actor, user_id: str, status: str) -> User:
    """Suspend or reactivate an approved user (an admin cannot suspend themself)."""
    authz.require(actor, "users.manage")
    if status not in ("suspended", "approved"):
        raise ValidationError("Status must be suspended or approved.")
    if user_id == actor.user_id:
        raise ValidationError("You cannot change your own status.")
    with session_scope() as s:
        user = s.get(User, user_id)
        if user is None:
            raise ValidationError("User not found.")
        if status == "approved" and user.role is None:
            raise ValidationError("Approve the access request first.")
        user.status = status
        s.add(user)
    _log(actor, "user_suspended" if status == "suspended" else "user_reactivated", user)
    return user


def touch(user_id: str) -> None:
    with session_scope() as s:
        user = s.get(User, user_id)
        if user is not None:
            user.last_seen_at = utcnow()


def needs_privacy_acceptance(user: User, settings: config.Settings) -> bool:
    return bool(settings.privacy_notice_version) and \
        user.privacy_version != settings.privacy_notice_version


def accept_privacy(user_id: str, settings: config.Settings) -> None:
    with session_scope() as s:
        user = s.get(User, user_id)
        if user is not None:
            user.privacy_version = settings.privacy_notice_version
            user.privacy_accepted_at = utcnow()
