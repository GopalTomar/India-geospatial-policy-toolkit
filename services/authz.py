"""Authorisation in the service layer (not just hidden UI).

Every service function receives an ``Actor`` and calls ``require`` before reading
or writing. The role matrix follows the build brief (WS-C).
"""
from __future__ import annotations

from dataclasses import dataclass, field

ROLES = ("admin", "analyst", "state_representative", "reviewer", "viewer")
ALL_STATES = "*"


class PermissionDenied(Exception):
    """Raised when an actor may not perform an action (message is user-safe)."""


@dataclass(frozen=True)
class Actor:
    user_id: str
    role: str | None
    status: str
    state_codes: tuple[str, ...] = field(default_factory=tuple)
    email: str | None = field(default=None, repr=False)
    organisation: str | None = None
    purpose: str | None = None
    session_id: int | None = None

    @property
    def approved(self) -> bool:
        return self.status == "approved" and self.role in ROLES

    def in_scope(self, state_code: str | None) -> bool:
        if state_code is None:
            return True
        return ALL_STATES in self.state_codes or state_code in self.state_codes


# action -> roles allowed. Read-type actions are listed explicitly too.
PERMISSIONS: dict[str, frozenset[str]] = {
    # administration
    "users.manage": frozenset({"admin"}),
    "audit.view": frozenset({"admin"}),
    "telemetry.view": frozenset({"admin"}),
    "backup.run": frozenset({"admin"}),
    "library.manage": frozenset({"admin"}),
    "budget.view": frozenset({"admin"}),
    # assessment set-up and engines
    "assessment.create": frozenset({"analyst"}),
    "assignment.manage": frozenset({"analyst"}),
    "engine.run": frozenset({"analyst", "state_representative"}),
    "preview.view": frozenset({"analyst", "state_representative", "reviewer", "viewer"}),
    # State inputs (only the State's representative)
    "response.write": frozenset({"state_representative"}),
    "evidence.upload": frozenset({"state_representative"}),
    "gap.select": frozenset({"state_representative"}),
    "comment.write": frozenset({"state_representative"}),
    "version.confirm": frozenset({"state_representative"}),
    # review
    "evidence.verify": frozenset({"reviewer"}),
    "dispute.resolve": frozenset({"reviewer"}),
    "legal.set_status": frozenset({"reviewer"}),
    # reading and downloading
    "assessment.read": frozenset(ROLES),
    "evidence.download": frozenset({"admin", "analyst", "state_representative", "reviewer",
                                    "viewer"}),
    "deliverable.download": frozenset({"analyst", "state_representative", "reviewer",
                                       "viewer"}),
    # AI
    "llm.polish": frozenset({"analyst", "state_representative"}),
    "copilot.query": frozenset(ROLES),
}

# Actions that are not about one State's content (no scope check).
UNSCOPED = {"users.manage", "audit.view", "telemetry.view", "backup.run", "library.manage",
            "budget.view",
            "copilot.query"}


def allowed(actor: Actor | None, action: str, state_code: str | None = None) -> bool:
    if actor is None or not actor.approved:
        return False
    roles = PERMISSIONS.get(action)
    if roles is None or actor.role not in roles:
        return False
    if action in UNSCOPED:
        return True
    return actor.in_scope(state_code)


def require(actor: Actor | None, action: str, state_code: str | None = None) -> None:
    if action not in PERMISSIONS:
        raise PermissionDenied(f"Unknown action: {action}")
    if not allowed(actor, action, state_code):
        raise PermissionDenied("You do not have permission to do this.")


def scope_for(role: str | None, state_code: str | None, scope_states) -> tuple[str, ...]:
    """Effective State scope: admin sees all; a State representative exactly one State;
    analyst/reviewer/viewer the admin-assigned list."""
    if role == "admin":
        return (ALL_STATES,)
    if role == "state_representative":
        return (state_code,) if state_code else ()
    return tuple(sorted(set(scope_states or ())))
