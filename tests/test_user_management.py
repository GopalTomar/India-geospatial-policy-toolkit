"""Administrator user management: returning users, role and State/UT changes, suspension
and reactivation, last-administrator protection, the admin audit log, and server-side
checks that a stale or forged actor cannot bypass. Fictional Testland users only; no
Supabase or network access (sign-in is mocked)."""
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError

import config
from core import auth
from core.database import session_scope
from core.models import AdminAuditLog, User
from services import authz, login, users
from services.authz import PermissionDenied

LOCAL = config.load_settings({"APP_ENV": "local", "ADMIN_EMAILS": "admin@example.org"})
ROOT = Path(__file__).resolve().parents[1]


class FakeSupabase:
    """Stands in for Supabase Auth: code 123456 is valid; the auth id is configurable
    per email (to model a re-created Supabase auth record)."""

    def __init__(self, ids=None):
        self.ids = ids or {}
        self.sent = []

    def send_code(self, email):
        self.sent.append(email)

    def verify_code(self, email, code):
        if code != "123456":
            raise auth.AuthError("The code is invalid or has expired. Request a new code.")
        return auth.AuthSession(self.ids.get(email, "uid-" + email), email, "at", "rt",
                                2_000_000_000)

    def refresh(self, s):
        return s

    def sign_out(self, s):
        pass


def sign_in(email, provider):
    """What ui.auth_gate.require_actor does after a verified code, minus Streamlit."""
    sess = login.verify_code(email, "123456", provider)
    user = users.resolve_user(sess.user_id, sess.email)
    if user is not None:
        user = users.apply_admin_bootstrap(user, LOCAL)
    gate = users.gate_for(user)
    return gate, (users.actor_for(user) if gate == "approved" else None)


def count_users(email=None):
    with session_scope() as s:
        q = select(func.count()).select_from(User)
        if email:
            q = q.where(User.email == email)
        return s.scalar(q)


def audit_rows(target):
    with session_scope() as s:
        return list(s.scalars(select(AdminAuditLog).where(
            AdminAuditLog.target_user_id == target).order_by(AdminAuditLog.id)))


def fresh(uid):
    return users.actor_for(users.get_user(uid))


# --- authentication: returning users ------------------------------------------
def test_existing_approved_user_signs_in_without_new_record(people):
    before = count_users()
    p = FakeSupabase({"rep.tl@example.org": "rep"})
    gate, a = sign_in("rep.tl@example.org", p)
    assert gate == "approved" and a.user_id == "rep" and a.role == "state_representative"
    assert a.state_codes == ("TL",)
    assert count_users() == before


def test_returning_user_with_recreated_auth_id_keeps_their_account(people):
    """Supabase auth record re-created → new auth id; the existing account (same id,
    role, scope) is found by verified email, and no duplicate is created."""
    before = count_users()
    p = FakeSupabase({"viewer.tl@example.org": "brand-new-auth-id"})
    gate, a = sign_in("viewer.tl@example.org", p)
    assert gate == "approved" and a.user_id == "view" and a.role == "viewer"
    assert count_users() == before and count_users("viewer.tl@example.org") == 1
    assert users.get_user("brand-new-auth-id") is None


def test_onboarding_refuses_duplicate_email(people):
    form = users.OnboardingForm("Dup", "Officer", "Org", None, "TL", "Research", None,
                                "viewer", True)
    with pytest.raises(users.ValidationError, match="already exists"):
        users.submit_onboarding("another-id", "VIEWER.tl@example.org", form, LOCAL)
    assert count_users("viewer.tl@example.org") == 1


@pytest.mark.parametrize("status", ["suspended", "rejected", "pending"])
def test_unapproved_existing_user_cannot_reach_workspace(people, status):
    with session_scope() as s:
        s.get(User, "rev").status = status
    gate, a = sign_in("reviewer.tl@example.org", FakeSupabase({"reviewer.tl@example.org": "rev"}))
    assert gate == status and a is None
    # even a hand-built actor from the stored row is refused by every service check
    stored = users.actor_for(users.get_user("rev"))
    assert not any(authz.allowed(stored, action, "TL") for action in authz.PERMISSIONS)


def test_new_email_goes_to_onboarding_and_anonymised_is_closed(people):
    assert sign_in("new.person@example.org", FakeSupabase())[0] == "onboarding"
    from services import admin
    admin.anonymise_user(people["adm"], "view")
    assert users.gate_for(users.get_user("view")) == "closed"


def test_invalid_missing_and_expired_codes_are_refused(people):
    p = FakeSupabase()
    for bad in ("", "12", "abcdef"):
        with pytest.raises(auth.AuthError, match="6-digit"):
            login.verify_code("rep.tl@example.org", bad, p)
    with pytest.raises(auth.AuthError, match="invalid or has expired"):
        login.verify_code("rep.tl@example.org", "654321", p)


def test_reactivated_user_regains_access(people):
    adm = people["adm"]
    users.suspend(adm, "ana", "Left the project")
    p = FakeSupabase({"analyst@example.org": "ana"})
    assert sign_in("analyst@example.org", p)[0] == "suspended"
    users.reactivate(adm, "ana")
    gate, a = sign_in("analyst@example.org", p)
    assert gate == "approved" and a.role == "analyst" and a.state_codes == ("TL",)


def test_admin_emails_promotes_only_pending_accounts(people):
    form = users.OnboardingForm("Late Admin", "Officer", "Org", None, "TL", "Research", None,
                                "viewer", True)
    users.submit_onboarding("late", "late.admin@example.org", form, LOCAL)
    settings = config.load_settings({"APP_ENV": "local",
                                     "ADMIN_EMAILS": "admin@example.org,late.admin@example.org"})
    u = users.apply_admin_bootstrap(users.get_user("late"), settings)
    assert (u.role, u.status, u.approved_by) == ("admin", "approved", users.BOOTSTRAP_ACTOR)
    assert audit_rows("late")[-1].action == "approve"
    # a suspended account is never re-approved by the secret
    users.suspend(people["adm"], "late")
    u = users.apply_admin_bootstrap(users.get_user("late"), settings)
    assert u.status == "suspended"


# --- administrator permissions ------------------------------------------------
def test_admin_page_access_admin_only(people):
    assert authz.allowed(people["adm"], "users.manage")
    for k in ("ana", "rep", "rev", "view"):
        assert not authz.allowed(people[k], "users.manage")
        assert not authz.allowed(people[k], "audit.view")


@pytest.mark.parametrize("who", ["ana", "rep", "rev", "view"])
def test_non_admin_cannot_manage_accounts(people, who):
    a = people[who]
    calls = [lambda: users.change_role(a, a.user_id, "admin"),          # self-promotion
             lambda: users.change_role(a, "view", "analyst"),
             lambda: users.suspend(a, "rep2"),
             lambda: users.reactivate(a, "rep2"),
             lambda: users.set_state_access(a, "view", scope_states=["TL", "IN-KL"]),
             lambda: users.decide(a, "view", True),
             lambda: users.user_directory(a),
             lambda: users.admin_audit(a)]
    for call in calls:
        with pytest.raises(PermissionDenied):
            call()
    assert users.get_user(a.user_id).role == a.role


def test_suspended_user_actions_refused(people):
    users.suspend(people["adm"], "rev")
    with pytest.raises(PermissionDenied):
        users.change_role(fresh("rev"), "view", "analyst")


# --- user management ----------------------------------------------------------
def test_change_viewer_to_analyst_then_reviewer_preserves_profile(people):
    adm = people["adm"]
    before = users.get_user("view")
    u = users.change_role(adm, "view", "analyst", "Needs to run previews")
    assert u.role == "analyst" and u.status == "approved" and u.scope_states == ["TL"]
    u = users.change_role(adm, "view", "reviewer")
    after = users.get_user("view")
    assert after.role == "reviewer"
    for field in ("id", "email", "full_name", "designation", "organisation", "state_code",
                  "requested_role", "purpose", "privacy_version", "created_at",
                  "approved_by", "approved_at"):
        assert getattr(after, field) == getattr(before, field), field
    assert fresh("view").role == "reviewer"      # next request sees the new role
    rows = [r for r in audit_rows("view") if r.action != "approve"]   # fixture approvals
    assert [(r.action, r.old_role, r.new_role, r.actor_id) for r in rows] == [
        ("change_role", "viewer", "analyst", "adm"),
        ("change_role", "analyst", "reviewer", "adm")]
    assert rows[0].reason == "Needs to run previews" and rows[0].at is not None


def test_role_change_validates_role_and_scope(people):
    adm = people["adm"]
    with pytest.raises(users.ValidationError, match="valid role"):
        users.change_role(adm, "view", "superuser")
    with pytest.raises(users.ValidationError, match="already has"):
        users.change_role(adm, "view", "viewer")
    with pytest.raises(users.ValidationError, match="Unknown State/UT"):
        users.change_role(adm, "view", "analyst", scope_states=["XX"])
    with pytest.raises(users.ValidationError, match="your own role"):
        users.change_role(adm, adm.user_id, "viewer")
    # representative needs a State/UT: the admin account registered as "Other"
    users.change_role(adm, "rev", "admin")
    with pytest.raises(users.ValidationError, match="needs a State/UT"):
        users.change_role(fresh("rev"), "adm", "state_representative")
    assert users.get_user("view").role == "viewer"


def test_cannot_change_role_of_pending_user(people):
    form = users.OnboardingForm("P", "Officer", "Org", None, "TL", "Research", None,
                                "viewer", True)
    users.submit_onboarding("pend", "pend@example.org", form, LOCAL)
    with pytest.raises(users.ValidationError, match="access request first"):
        users.change_role(people["adm"], "pend", "analyst")


def test_suspend_and_reactivate_keep_role_scope_and_history(people):
    adm = people["adm"]
    users.suspend(adm, "rev", "On leave")
    u = users.get_user("rev")
    assert (u.status, u.role, u.scope_states) == ("suspended", "reviewer", ["TL"])
    assert not fresh("rev").approved
    with pytest.raises(users.ValidationError, match="Only approved"):
        users.suspend(adm, "rev")
    users.reactivate(adm, "rev", "Back from leave")
    u = users.get_user("rev")
    assert (u.status, u.role, u.scope_states, u.id) == ("approved", "reviewer", ["TL"], "rev")
    with pytest.raises(users.ValidationError, match="Only suspended"):
        users.reactivate(adm, "rev")
    rows = [r for r in audit_rows("rev") if r.action != "approve"]
    assert [(r.action, r.old_status, r.new_status, r.reason) for r in rows] == [
        ("suspend", "approved", "suspended", "On leave"),
        ("reactivate", "suspended", "approved", "Back from leave")]


def test_admin_cannot_suspend_self(people):
    with pytest.raises(users.ValidationError, match="your own status"):
        users.suspend(people["adm"], people["adm"].user_id)


def test_update_geographical_assignments(people):
    adm = people["adm"]
    u = users.set_state_access(adm, "view", scope_states=["TL", "IN-KL"], reason="Added Kerala")
    assert u.scope_states == ["IN-KL", "TL"]
    a = fresh("view")
    assert a.in_scope("IN-KL") and a.in_scope("TL") and not a.in_scope("IN-MH")
    u = users.set_state_access(adm, "rep", state_code="IN-KL")
    assert fresh("rep").state_codes == ("IN-KL",)
    with pytest.raises(users.ValidationError, match="all States"):
        users.set_state_access(adm, "adm", scope_states=["TL"])
    with pytest.raises(users.ValidationError, match="at least one"):
        users.set_state_access(adm, "view", scope_states=[])
    with pytest.raises(users.ValidationError, match="Unknown"):
        users.set_state_access(adm, "rep", state_code="XX")
    with pytest.raises(users.ValidationError, match="No change"):
        users.set_state_access(adm, "rep", state_code="IN-KL")
    row = audit_rows("view")[-1]
    assert row.action == "change_scope"
    assert row.old_scope["scope_states"] == ["TL"]
    assert row.new_scope["scope_states"] == ["IN-KL", "TL"]


def test_scope_change_moves_access_between_states(people):
    """After an admin moves a representative to another State/UT, their old State's
    assessments are refused by the service layer."""
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.get_assessment(people["rep"], aid)
    users.set_state_access(people["adm"], "rep", state_code="IN-KL")
    with pytest.raises(PermissionDenied):
        A.get_assessment(fresh("rep"), aid)


def test_last_active_admin_cannot_be_removed(people):
    adm = people["adm"]
    users.change_role(adm, "ana", "admin")            # a second admin
    second = fresh("ana")
    users.change_role(second, "adm", "analyst", scope_states=["TL"])   # allowed: 1 remains
    with pytest.raises(users.ValidationError, match="your own"):
        users.change_role(second, "ana", "viewer")
    # the database itself refuses, whatever code path issues the write
    with pytest.raises(DatabaseError, match="last active administrator"), session_scope() as s:
        s.execute(text("UPDATE users SET status='suspended' WHERE id='ana'"))
    with pytest.raises(DatabaseError, match="last active administrator"), session_scope() as s:
        s.execute(text("UPDATE users SET role='viewer' WHERE id='ana'"))
    assert users.get_user("ana").role == "admin"


def test_suspended_admin_can_no_longer_act(people):
    users.change_role(people["adm"], "ana", "admin")
    users.suspend(fresh("ana"), "adm")               # leaves ana as the only admin
    # the suspended admin's old actor is refused (server-side live check)
    with pytest.raises(PermissionDenied):
        users.suspend(people["adm"], "rev")
    assert users.get_user("rev").status == "approved"


def test_approve_reject_rules(people):
    adm = people["adm"]
    form = users.OnboardingForm("New", "Officer", "Org", None, "TL", "Research", None,
                                "viewer", True)
    users.submit_onboarding("n1", "n1@example.org", form, LOCAL)
    users.decide(adm, "n1", False, note="Not a government officer")
    with pytest.raises(users.ValidationError, match="rejected"):
        users.decide(adm, "n1", False)
    users.decide(adm, "n1", True, "viewer", ["TL"])      # rejected → approved later
    assert users.get_user("n1").status == "approved"
    with pytest.raises(users.ValidationError, match="approved"):
        users.decide(adm, "n1", False)                   # cannot "reject" an approved user
    assert [r.action for r in audit_rows("n1")] == ["reject", "approve"]
    assert audit_rows("n1")[0].reason == "Not a government officer"


def test_directory_filters_and_fields(people):
    adm = people["adm"]
    users.suspend(adm, "rev")
    rows = users.user_directory(adm)
    assert {r["user_id"] for r in rows} >= {"adm", "ana", "rep", "rev", "view"}
    one = next(r for r in rows if r["user_id"] == "rev")
    assert {"full_name", "email", "role", "status", "state_code", "scope_states",
            "created_at", "last_login"} <= set(one)
    assert [r["user_id"] for r in users.user_directory(adm, search="REVIEWER.tl")] == ["rev"]
    assert [r["user_id"] for r in users.user_directory(adm, search="person rev")] == ["rev"]
    assert {r["user_id"] for r in users.user_directory(adm, status="suspended")} == {"rev"}
    assert {r["user_id"] for r in users.user_directory(adm, role="state_representative")} == \
        {"rep", "rep2"}
    tl = {r["user_id"] for r in users.user_directory(adm, state_code="TL")}
    assert {"ana", "rep", "rev", "view"} <= tl
    assert not users.user_directory(adm, state_code="IN-KL", role="viewer")


def test_last_login_from_session_log(people):
    from services import telemetry
    telemetry.start_session(users.get_user("view"), "Research")
    row = next(r for r in users.user_directory(people["adm"]) if r["user_id"] == "view")
    assert row["last_login"] is not None


# --- security ------------------------------------------------------------------
def test_forged_admin_actor_is_refused_server_side(people):
    """A viewer's actor with role edited to admin (as if session state were tampered
    with) passes the role check but fails the live database check."""
    forged = replace(people["view"], role="admin", state_codes=(authz.ALL_STATES,))
    for call in (lambda: users.change_role(forged, "view", "admin"),
                 lambda: users.change_role(forged, "rep", "viewer", scope_states=["TL"]),
                 lambda: users.suspend(forged, "rep"),
                 lambda: users.set_state_access(forged, "view", scope_states=["IN-KL"]),
                 lambda: users.admin_audit(forged)):
        with pytest.raises(PermissionDenied):
            call()
    assert users.get_user("view").role == "viewer"
    assert users.get_user("rep").status == "approved"


def test_stale_admin_actor_refused_after_suspension(people):
    users.change_role(people["adm"], "ana", "admin")
    stale = fresh("ana")
    users.suspend(people["adm"], "ana")
    with pytest.raises(PermissionDenied):
        users.suspend(stale, "rev")


def test_suspended_session_loses_access_at_next_request(people):
    """require_actor re-reads the account on every page load: a session that was
    approved is refused once the account is suspended."""
    p = FakeSupabase({"rep.tl@example.org": "rep"})
    assert sign_in("rep.tl@example.org", p)[0] == "approved"
    users.suspend(people["adm"], "rep")
    gate, a = sign_in("rep.tl@example.org", p)        # what the next rerun computes
    assert gate == "suspended" and a is None


def test_admin_audit_log_is_append_only_and_admin_only(people):
    users.suspend(people["adm"], "view", "test")
    assert users.admin_audit(people["adm"])
    with pytest.raises(DatabaseError), session_scope() as s:
        s.execute(text("UPDATE admin_audit_log SET reason='changed'"))
    with pytest.raises(DatabaseError), session_scope() as s:
        s.execute(text("DELETE FROM admin_audit_log"))
    for k in ("ana", "rep", "rev"):
        with pytest.raises(PermissionDenied):
            users.admin_audit(people[k])
    with pytest.raises(PermissionDenied):
        users.admin_audit(None)


def test_migration_locks_down_new_table_for_api_roles():
    src = (ROOT / "migrations" / "versions" / "0007_user_admin_controls.py").read_text(
        encoding="utf-8")
    assert 'ALTER TABLE public."admin_audit_log" ENABLE ROW LEVEL SECURITY' in src
    assert 'REVOKE ALL ON TABLE public."admin_audit_log" FROM {role}' in src
    assert "NOT VALID" in src and "DROP TABLE" not in src.upper().split("DEF DOWNGRADE")[0]


def test_admin_ui_never_writes_users_directly():
    """The page calls services only; no SQL, models or service-role key in UI code."""
    for path in (ROOT / "pages_modules" / "admin.py", ROOT / "ui" / "auth_gate.py"):
        src = path.read_text(encoding="utf-8")
        for banned in ("session_scope", "core.models", "service_role", "sqlalchemy"):
            assert banned not in src, (path.name, banned)


# --- the page itself -------------------------------------------------------------
def _admin_app(actor):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_string(f"import sys\nsys.path.insert(0, {ROOT.as_posix()!r})\n"
                             "from pages_modules import admin\nadmin.render()\n",
                             default_timeout=60)
    at.session_state["_actor"] = actor
    return at


def test_admin_page_manages_a_user(people):
    at = _admin_app(people["adm"]).run()
    assert not at.exception
    assert [t.label for t in at.tabs][:3] == ["User management", "Pending approvals",
                                              "Audit log"]
    at.selectbox(key="um_pick").set_value("rev").run()
    assert not at.exception
    labels = {b.label for b in at.button}
    assert {"Edit role", "Update permissions", "Suspend"} <= labels
    # suspend with confirmation
    at.text_input(key="sus_reason_rev").set_value("On leave").run()
    at.checkbox(key="sus_ok_rev").check().run()
    next(b for b in at.button if b.key == "sus_btn_rev").click().run()
    assert not at.exception
    assert users.get_user("rev").status == "suspended"
    assert any("suspended" in s.value for s in at.success)
    # reactivate
    at.selectbox(key="um_pick").set_value("rev").run()
    at.checkbox(key="react_ok_rev").check().run()
    next(b for b in at.button if b.key == "react_btn_rev").click().run()
    assert users.get_user("rev").status == "approved"
    # change role
    at.selectbox(key="um_pick").set_value("view").run()
    at.selectbox(key="role_new_view").set_value("analyst").run()
    at.checkbox(key="role_ok_view").check().run()
    next(b for b in at.button if b.key == "role_btn_view").click().run()
    assert not at.exception
    assert users.get_user("view").role == "analyst"


def test_admin_page_refuses_non_admin(people):
    at = _admin_app(people["view"]).run()
    assert any("Administrators only" in e.value for e in at.error)
    assert not at.tabs
