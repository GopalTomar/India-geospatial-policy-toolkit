"""Users: sign-in resolution, onboarding, approval, and administrator user management
(roles, State/UT access, suspension and reactivation), with an append-only audit trail.

Every administrative function checks the permission with ``authz.require`` *and*
re-reads the acting administrator from the database (``_live_admin``), so a stale or
forged ``Actor`` cannot change accounts. The database also refuses to leave the toolkit
without an approved administrator (trigger from migration 0007).
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import DatabaseError

import config
from core.database import session_scope
from core.models import AccessRequest, AdminAuditLog, SessionLog, User, utcnow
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
STATUSES = ("pending", "approved", "rejected", "suspended")
STATUS_LABELS = {"pending": "Pending", "approved": "Approved", "rejected": "Rejected",
                 "suspended": "Suspended"}
# Roles whose State/UT access is the admin-assigned list (scope_states).
LIST_SCOPED_ROLES = ("analyst", "reviewer", "viewer")
BOOTSTRAP_ACTOR = "ADMIN_EMAILS"
REASON_MAX = 500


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


# ---------------------------------------------------------------------------
# Sign-in: find the existing account (never create a duplicate)
# ---------------------------------------------------------------------------
def resolve_user(auth_user_id: str, email: str | None) -> User | None:
    """The account for a verified sign-in: by Supabase auth id, else by the verified
    email address. The email fallback lets a returning user keep their existing
    account (same user id, role, State/UT access and history) when their Supabase
    auth record was re-created with a new id. Anonymised accounts never match by email.
    """
    with session_scope() as s:
        user = s.get(User, auth_user_id)
        if user is not None:
            return user
        email = (email or "").strip().lower()
        if not email:
            return None
        return s.scalars(select(User).where(func.lower(User.email) == email,
                                            User.anonymised_at.is_(None))).first()


def gate_for(user: User | None) -> str:
    """What a signed-in person may reach: onboarding, pending, rejected, suspended,
    closed (personal data deleted) or approved. Only 'approved' opens the workspace."""
    if user is None:
        return "onboarding"
    if user.anonymised_at is not None:
        return "closed"
    if user.status == "approved" and user.role in authz.ROLES:
        return "approved"
    if user.status in ("pending", "rejected", "suspended"):
        return user.status
    return "pending"  # unknown or incomplete state: never grant access


def apply_admin_bootstrap(user: User, settings: config.Settings) -> User:
    """A *pending* account whose verified sign-in email is listed in the ADMIN_EMAILS
    secret becomes an approved administrator (covers addresses added to the secret
    after the person first registered). Suspended or rejected accounts are never
    changed here: an administrator decided those. Recorded in the admin audit log."""
    if user.status != "pending" or user.anonymised_at is not None:
        return user
    if not user.email or user.email.lower() not in admin_emails(settings):
        return user
    now = utcnow()
    with session_scope() as s:
        row = s.get(User, user.id)
        if row is None or row.status != "pending":
            return row or user
        before = _snapshot(row)
        row.role, row.status = "admin", "approved"
        row.approved_by, row.approved_at = BOOTSTRAP_ACTOR, now
        for req in s.scalars(select(AccessRequest).where(AccessRequest.user_id == row.id,
                                                         AccessRequest.status == "pending")):
            req.status, req.decided_by, req.decided_at = "approved", BOOTSTRAP_ACTOR, now
        _audit(s, BOOTSTRAP_ACTOR, row, "approve", before,
               "Email listed in the ADMIN_EMAILS secret")
        return row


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
    email = email.lower()
    is_admin = email in admin_emails(settings)
    with session_scope() as s:
        if s.get(User, user_id) is not None:
            raise ValidationError("You have already submitted your details.")
        if s.scalars(select(User.id).where(func.lower(User.email) == email)).first():
            raise ValidationError("An account with this email address already exists. "
                                  "Sign out and sign in again to use it, or contact the "
                                  "administrator.")
        user = User(
            id=user_id, email=email, full_name=full_name, designation=designation,
            organisation=organisation, department=department,
            state_code=None if state_code == states.OTHER_CODE else state_code,
            requested_role=form.requested_role, purpose=form.purpose,
            purpose_other=purpose_other,
            privacy_version=settings.privacy_notice_version or "local-draft",
            privacy_accepted_at=now, scope_states=[],
            role="admin" if is_admin else None,
            status="approved" if is_admin else "pending",
            approved_by=BOOTSTRAP_ACTOR if is_admin else None,
            approved_at=now if is_admin else None)
        s.add(user)
        s.flush()
        s.add(AccessRequest(user_id=user_id, requested_role=form.requested_role,
                            state_code=user.state_code, purpose=form.purpose,
                            purpose_other=purpose_other,
                            status="approved" if is_admin else "pending",
                            decided_by=BOOTSTRAP_ACTOR if is_admin else None,
                            decided_at=now if is_admin else None))
    return user


# ---------------------------------------------------------------------------
# Administrator helpers
# ---------------------------------------------------------------------------
def _live_admin(s, actor: authz.Actor) -> User:
    """Re-read the acting administrator inside this transaction: the account must
    still exist, be approved and hold the admin role (defeats stale or forged actors)."""
    row = s.get(User, actor.user_id)
    if row is None or row.anonymised_at is not None or row.status != "approved" \
            or row.role != "admin":
        raise authz.PermissionDenied("You do not have permission to do this.")
    return row


def _active_admins(s, exclude: str | None = None) -> int:
    q = select(func.count()).select_from(User).where(
        User.role == "admin", User.status == "approved", User.anonymised_at.is_(None))
    if exclude is not None:
        q = q.where(User.id != exclude)
    return s.scalar(q) or 0


def _target(s, user_id: str) -> User:
    user = s.get(User, user_id)
    if user is None:
        raise ValidationError("User not found.")
    if user.anonymised_at is not None:
        raise ValidationError("This account's personal data was deleted; it cannot be changed.")
    return user


def _scope_of(user: User) -> dict:
    return {"state_code": user.state_code, "scope_states": sorted(user.scope_states or [])}


def _snapshot(user: User) -> dict:
    return {"role": user.role, "status": user.status, "scope": _scope_of(user)}


def _reason(reason: str | None) -> str | None:
    return _clean(reason, "Reason", REASON_MAX, required=False)


def _audit(s, actor_id: str, user: User, action: str, before: dict,
           reason: str | None = None) -> None:
    s.add(AdminAuditLog(actor_id=actor_id, target_user_id=user.id, action=action,
                        old_role=before["role"], new_role=user.role,
                        old_status=before["status"], new_status=user.status,
                        old_scope=before["scope"], new_scope=_scope_of(user),
                        reason=reason))


def _validated_scope(codes) -> list[str]:
    scope = sorted({c for c in (codes or []) if c})
    for code in scope:
        if not states.is_valid_state(code):
            raise ValidationError(f"Unknown State/UT code: {code}")
    return scope


def _apply_role_scope(user: User, role: str, state_code: str | None = None,
                      scope_states: list[str] | None = None) -> None:
    """Set role-appropriate State/UT access on `user` (validated). Values not used by
    the new role are kept, so a later change back restores them."""
    if role == "state_representative":
        code = state_code or user.state_code
        if not code:
            raise ValidationError("A State representative needs a State/UT.")
        if not states.is_valid_state(code):
            raise ValidationError(f"Unknown State/UT code: {code}")
        user.state_code = code
    elif role in LIST_SCOPED_ROLES:
        if scope_states is not None:
            scope = _validated_scope(scope_states)
        else:
            scope = sorted(user.scope_states or []) or \
                ([user.state_code] if user.state_code else [])
            scope = _validated_scope(scope)
        if not scope:
            raise ValidationError("Assign at least one State/UT to this role.")
        user.scope_states = scope


def _commit_guarded(fn):
    """Run a write; turn the database's last-administrator refusal into a message."""
    try:
        return fn()
    except DatabaseError as exc:
        if "last active administrator" in str(exc):
            raise ValidationError("This would leave the toolkit without an active "
                                  "administrator. Approve another administrator first.") \
                from exc
        raise


def _log(actor, event, user):
    from services import telemetry

    telemetry.log_event(actor, event, entity_type="user", entity_id=user.id,
                        state_code=user.state_code, meta={"role": user.role})


# ---------------------------------------------------------------------------
# Approvals
# ---------------------------------------------------------------------------
def pending_requests(actor: authz.Actor) -> list[dict]:
    authz.require(actor, "users.manage")
    with session_scope() as s:
        rows = s.execute(select(AccessRequest, User).join(User, User.id == AccessRequest.user_id)
                         .where(AccessRequest.status == "pending", User.status == "pending")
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
    """Approve (with role and State scope) a pending or rejected user, or reject a
    pending one."""
    authz.require(actor, "users.manage")
    note = _reason(note)
    with session_scope() as s:
        _live_admin(s, actor)
        user = _target(s, user_id)
        allowed_from = ("pending", "rejected") if approve else ("pending",)
        if user.status not in allowed_from:
            raise ValidationError(
                f"This account is {user.status}; only "
                f"{' or '.join(allowed_from)} accounts can be "
                f"{'approved' if approve else 'rejected'} here.")
        before = _snapshot(user)
        req = s.scalars(select(AccessRequest).where(AccessRequest.user_id == user_id,
                                                    AccessRequest.status == "pending")).first()
        now = utcnow()
        if approve:
            role = role or user.requested_role
            if role not in authz.ROLES:
                raise ValidationError("Choose a valid role.")
            _apply_role_scope(user, role, scope_states=scope_states or None)
            user.role, user.status = role, "approved"
            user.approved_by, user.approved_at = actor.user_id, now
        else:
            user.status = "rejected"
        if req is not None:
            req.status = "approved" if approve else "rejected"
            req.decided_by, req.decided_at, req.note = actor.user_id, now, note
        _audit(s, actor.user_id, user, "approve" if approve else "reject", before, note)
        s.add(user)
    _log(actor, "access_approved" if approve else "access_rejected", user)
    return user


# ---------------------------------------------------------------------------
# Account status, role and State/UT access
# ---------------------------------------------------------------------------
def set_status(actor: authz.Actor, user_id: str, status: str,
               reason: str | None = None) -> User:
    """Suspend an approved user, or reactivate a suspended one. The account, its role,
    State/UT access and history are kept either way. An administrator cannot change
    their own status, and the last active administrator cannot be suspended."""
    authz.require(actor, "users.manage")
    if status not in ("suspended", "approved"):
        raise ValidationError("Status must be suspended or approved.")
    reason = _reason(reason)

    def write():
        with session_scope() as s:
            _live_admin(s, actor)
            if user_id == actor.user_id:
                raise ValidationError("You cannot change your own status.")
            user = _target(s, user_id)
            if status == "suspended" and user.status != "approved":
                raise ValidationError("Only approved accounts can be suspended.")
            if status == "approved":
                if user.status != "suspended":
                    raise ValidationError("Only suspended accounts can be reactivated.")
                if user.role not in authz.ROLES:
                    raise ValidationError("Approve the access request first.")
            if status == "suspended" and user.role == "admin" and \
                    _active_admins(s, exclude=user.id) == 0:
                raise ValidationError("You cannot suspend the last active administrator.")
            before = _snapshot(user)
            user.status = status
            _audit(s, actor.user_id, user,
                   "suspend" if status == "suspended" else "reactivate", before, reason)
            s.add(user)
            return user

    user = _commit_guarded(write)
    _log(actor, "user_suspended" if status == "suspended" else "user_reactivated", user)
    return user


def suspend(actor: authz.Actor, user_id: str, reason: str | None = None) -> User:
    return set_status(actor, user_id, "suspended", reason)


def reactivate(actor: authz.Actor, user_id: str, reason: str | None = None) -> User:
    return set_status(actor, user_id, "approved", reason)


def change_role(actor: authz.Actor, user_id: str, new_role: str, reason: str | None = None,
                state_code: str | None = None,
                scope_states: list[str] | None = None) -> User:
    """Change an existing account's role (no re-registration). Status and profile are
    kept; State/UT access is set as the new role needs (optionally given here).
    Administrators cannot change their own role, and the last active administrator
    cannot be demoted. Takes effect on the user's next page load."""
    authz.require(actor, "users.manage")
    if new_role not in authz.ROLES:
        raise ValidationError("Choose a valid role.")
    reason = _reason(reason)

    def write():
        with session_scope() as s:
            _live_admin(s, actor)
            if user_id == actor.user_id:
                raise ValidationError("You cannot change your own role. "
                                      "Ask another administrator.")
            user = _target(s, user_id)
            if user.status not in ("approved", "suspended"):
                raise ValidationError("Approve or reject the access request first.")
            if user.role == new_role and state_code is None and scope_states is None:
                raise ValidationError("The user already has this role.")
            if user.role == "admin" and new_role != "admin" and user.status == "approved" \
                    and _active_admins(s, exclude=user.id) == 0:
                raise ValidationError("You cannot remove the last active administrator.")
            before = _snapshot(user)
            _apply_role_scope(user, new_role, state_code, scope_states)
            user.role = new_role
            _audit(s, actor.user_id, user, "change_role", before, reason)
            s.add(user)
            return user

    user = _commit_guarded(write)
    _log(actor, "user_role_changed", user)
    return user


def set_state_access(actor: authz.Actor, user_id: str, state_code: str | None = None,
                     scope_states: list[str] | None = None,
                     reason: str | None = None) -> User:
    """Change an account's State/UT access: a State representative's single State/UT
    (`state_code`), or the list for analysts, reviewers and viewers (`scope_states`).
    Administrators always have every State/UT."""
    authz.require(actor, "users.manage")
    reason = _reason(reason)
    with session_scope() as s:
        _live_admin(s, actor)
        user = _target(s, user_id)
        if user.role == "admin":
            raise ValidationError("Administrators have access to all States/UTs.")
        if user.role not in authz.ROLES:
            raise ValidationError("Approve the access request first.")
        before = _snapshot(user)
        if user.role == "state_representative":
            if not state_code:
                raise ValidationError("Choose the State/UT for this State representative.")
            _apply_role_scope(user, user.role, state_code=state_code)
        else:
            if scope_states is None:
                raise ValidationError("Choose at least one State/UT.")
            _apply_role_scope(user, user.role, scope_states=scope_states)
        if _scope_of(user) == before["scope"]:
            raise ValidationError("No change to State/UT access.")
        _audit(s, actor.user_id, user, "change_scope", before, reason)
        s.add(user)
    _log(actor, "user_scope_changed", user)
    return user


# ---------------------------------------------------------------------------
# Directory and audit trail
# ---------------------------------------------------------------------------
def _last_logins(s) -> dict[str, object]:
    rows = s.execute(select(SessionLog.user_id, func.max(SessionLog.started_at))
                     .group_by(SessionLog.user_id)).all()
    return dict(rows)


def user_directory(actor: authz.Actor, search: str | None = None, role: str | None = None,
                   status: str | None = None, state_code: str | None = None,
                   include_anonymised: bool = False) -> list[dict]:
    """Every account with role, status, State/UT access, registration date and last
    sign-in (start of the latest session, else last activity). Filters combine."""
    authz.require(actor, "users.manage")
    term = (search or "").strip().lower()
    with session_scope() as s:
        logins = _last_logins(s)
        out = []
        for u in s.scalars(select(User).order_by(User.created_at)).all():
            if u.anonymised_at is not None and not include_anonymised:
                continue
            if term and term not in (u.full_name or "").lower() \
                    and term not in (u.email or "").lower():
                continue
            if role and u.role != role:
                continue
            if status and u.status != status:
                continue
            access = authz.scope_for(u.role, u.state_code, u.scope_states)
            if state_code and u.state_code != state_code and state_code not in access:
                continue
            out.append({
                "user_id": u.id, "full_name": u.full_name, "email": u.email,
                "designation": u.designation, "organisation": u.organisation,
                "department": u.department, "role": u.role,
                "requested_role": u.requested_role, "status": u.status,
                "state_code": u.state_code, "scope_states": sorted(u.scope_states or []),
                "access": list(access), "purpose": u.purpose,
                "created_at": u.created_at, "approved_by": u.approved_by,
                "approved_at": u.approved_at,
                "last_login": logins.get(u.id) or u.last_seen_at,
                "anonymised": u.anonymised_at is not None,
            })
        return out


AUDIT_COLUMNS = ("at", "action", "actor_id", "target_user_id", "old_role", "new_role",
                 "old_status", "new_status", "old_scope", "new_scope", "reason")


def admin_audit(actor: authz.Actor, target_user_id: str | None = None,
                limit: int = 500) -> list[dict]:
    """Administrator actions on accounts, newest first (administrators only)."""
    authz.require(actor, "audit.view")
    q = select(AdminAuditLog).order_by(AdminAuditLog.at.desc(), AdminAuditLog.id.desc())
    if target_user_id:
        q = q.where(AdminAuditLog.target_user_id == target_user_id)
    with session_scope() as s:
        _live_admin(s, actor)
        return [{c: getattr(r, c) for c in AUDIT_COLUMNS}
                for r in s.scalars(q.limit(limit)).all()]


# ---------------------------------------------------------------------------
# Activity and privacy notice
# ---------------------------------------------------------------------------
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
