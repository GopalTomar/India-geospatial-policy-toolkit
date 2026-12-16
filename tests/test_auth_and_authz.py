"""WS-C: sign-in rules, onboarding/approval, and the service-layer role matrix."""
from datetime import timedelta

import pytest

import config
from core import auth
from core.models import utcnow
from services import authz, login, users
from services.authz import Actor, PermissionDenied, require

LOCAL = config.load_settings({"APP_ENV": "local", "ADMIN_EMAILS": "admin@example.org"})


def actor(role, states=("TL",), status="approved", uid="u1"):
    return Actor(user_id=uid, role=role, status=status,
                 state_codes=authz.scope_for(role, states[0] if states else None, states))


# --- role matrix: one assertion per brief row --------------------------------
MATRIX = [
    # (role, action, allowed)
    ("admin", "users.manage", True), ("admin", "telemetry.view", True),
    ("admin", "backup.run", True), ("admin", "library.manage", True),
    ("admin", "response.write", False), ("admin", "evidence.upload", False),
    ("admin", "gap.select", False), ("admin", "version.confirm", False),
    ("analyst", "assessment.create", True), ("analyst", "assignment.manage", True),
    ("analyst", "engine.run", True), ("analyst", "preview.view", True),
    ("analyst", "version.confirm", False), ("analyst", "evidence.verify", False),
    ("analyst", "response.write", False), ("analyst", "users.manage", False),
    ("state_representative", "response.write", True),
    ("state_representative", "evidence.upload", True),
    ("state_representative", "gap.select", True),
    ("state_representative", "comment.write", True),
    ("state_representative", "version.confirm", True),
    ("state_representative", "deliverable.download", True),
    ("state_representative", "evidence.verify", False),
    ("state_representative", "assessment.create", False),
    ("reviewer", "evidence.verify", True), ("reviewer", "dispute.resolve", True),
    ("reviewer", "legal.set_status", True), ("reviewer", "version.confirm", False),
    ("reviewer", "response.write", False),
    ("viewer", "assessment.read", True), ("viewer", "preview.view", True),
    ("viewer", "response.write", False), ("viewer", "evidence.upload", False),
    ("viewer", "gap.select", False), ("viewer", "comment.write", False),
    ("viewer", "version.confirm", False), ("viewer", "evidence.verify", False),
    ("viewer", "assessment.create", False),
]


@pytest.mark.parametrize("role,action,ok", MATRIX)
def test_role_matrix(role, action, ok):
    a = actor(role)
    if ok:
        require(a, action, "TL")
    else:
        with pytest.raises(PermissionDenied):
            require(a, action, "TL")


@pytest.mark.parametrize("role", ["state_representative", "reviewer", "viewer", "analyst"])
def test_cross_state_denied(role):
    with pytest.raises(PermissionDenied):
        require(actor(role, ("TL",)), "assessment.read", "IN-KL")


def test_admin_reads_all_states_but_cannot_edit():
    a = actor("admin", ())
    require(a, "assessment.read", "IN-KL")
    with pytest.raises(PermissionDenied):
        require(a, "response.write", "IN-KL")


@pytest.mark.parametrize("status", ["pending", "suspended", "rejected"])
def test_unapproved_users_denied_everything(status):
    a = actor("state_representative", status=status)
    for action in authz.PERMISSIONS:
        assert not authz.allowed(a, action, "TL")


def test_none_actor_and_unknown_action_denied():
    with pytest.raises(PermissionDenied):
        require(None, "assessment.read", "TL")
    with pytest.raises(PermissionDenied):
        require(actor("admin"), "no.such.action")


def test_state_representative_scope_is_one_state():
    assert authz.scope_for("state_representative", "TL", ["IN-KL", "TL"]) == ("TL",)
    assert authz.scope_for("admin", None, []) == (authz.ALL_STATES,)
    assert authz.scope_for("reviewer", "TL", ["TL", "IN-KL"]) == ("IN-KL", "TL")


# --- sign-in rules ------------------------------------------------------------
class FakeProvider:
    def __init__(self):
        self.sent = []

    def send_code(self, email):
        self.sent.append(email)

    def verify_code(self, email, code):
        if code != "123456":
            raise auth.AuthError("The code is invalid or has expired. Request a new code.")
        return auth.AuthSession("uid-" + email, email, "at", "rt", 2_000_000_000)

    def refresh(self, s):
        return s

    def sign_out(self, s):
        pass


def test_email_validation():
    assert auth.normalise_email("  Person@Example.ORG ") == "person@example.org"
    for bad in ("", "not-an-email", "a@b", "x@@example.org"):
        with pytest.raises(auth.AuthError):
            auth.normalise_email(bad)


def test_code_format_checked_before_provider():
    p = FakeProvider()
    with pytest.raises(auth.AuthError):
        login.verify_code("a@example.org", "12ab", p)
    assert login.verify_code("a@example.org", " 123456 ", p).email == "a@example.org"


def test_otp_throttle_60s_and_5_per_hour(fresh_db):
    p = FakeProvider()
    t0 = utcnow()
    login.request_code("throttle@example.org", p, now=t0)
    with pytest.raises(login.ThrottleError):
        login.request_code("throttle@example.org", p, now=t0 + timedelta(seconds=30))
    for i in range(1, 5):
        login.request_code("throttle@example.org", p, now=t0 + timedelta(minutes=2 * i))
    with pytest.raises(login.ThrottleError):
        login.request_code("throttle@example.org", p, now=t0 + timedelta(minutes=11))
    login.request_code("throttle@example.org", p, now=t0 + timedelta(minutes=70))
    assert len(p.sent) == 6
    # other addresses are independent
    login.request_code("other@example.org", p, now=t0 + timedelta(seconds=1))


def test_session_lifetime_rules():
    s = auth.AuthSession("u", "a@example.org", "at", "rt", expires_at=10_000)
    assert auth.needs_refresh(s, now=10_000 - 100)
    assert not auth.needs_refresh(s, now=10_000 - 1000)
    assert auth.is_idle(0, 60, now=61 * 60)
    assert not auth.is_idle(0, 60, now=59 * 60)
    assert "rt" not in repr(s) and "at'" not in repr(s)


def test_dev_bypass_only_local_and_only_example_users():
    prod = config.load_settings({"APP_ENV": "production", "DEV_AUTH_BYPASS": "1"})
    with pytest.raises(auth.AuthError):
        auth.DevBypassProvider(prod)
    dev = auth.DevBypassProvider(config.load_settings({"APP_ENV": "local", "DEV_AUTH_BYPASS": "1"}))
    with pytest.raises(auth.AuthError):
        dev.verify_code("someone@gov.example.com", "000000")
    assert all(e.endswith("@example.org") for e in auth.DEV_USERS)


def test_supabase_provider_requires_configuration():
    with pytest.raises(auth.AuthError):
        auth.SupabaseAuthProvider(config.load_settings({"APP_ENV": "local"}))


# --- onboarding and approval ---------------------------------------------------
def form(**over):
    base = dict(full_name="Test Person", designation="Officer", organisation="Testland Dept",
                department="IT", state_code="TL", purpose="Drafting State policy",
                purpose_other=None, requested_role="state_representative",
                privacy_accepted=True)
    base.update(over)
    return users.OnboardingForm(**base)


def test_onboarding_creates_pending_user_and_request(fresh_db):
    u = users.submit_onboarding("u-rep", "rep.tl@example.org", form(), LOCAL)
    assert u.status == "pending" and u.role is None
    assert u.privacy_accepted_at is not None
    admin = users.submit_onboarding("u-admin", "admin@example.org",
                                    form(requested_role="analyst", state_code="OTHER"), LOCAL)
    assert admin.status == "approved" and admin.role == "admin"
    a = users.actor_for(admin)
    reqs = users.pending_requests(a)
    assert [r["user_id"] for r in reqs] == ["u-rep"]
    approved = users.decide(a, "u-rep", True)
    assert approved.role == "state_representative" and approved.status == "approved"
    assert users.actor_for(users.get_user("u-rep")).state_codes == ("TL",)
    users.set_status(a, "u-rep", "suspended")
    assert not users.actor_for(users.get_user("u-rep")).approved


@pytest.mark.parametrize("over,msg", [
    ({"privacy_accepted": False}, "privacy"),
    ({"full_name": " "}, "Full name"),
    ({"purpose": "Other", "purpose_other": ""}, "Purpose"),
    ({"requested_role": "admin"}, "role"),
    ({"state_code": "OTHER"}, "State representative"),
    ({"state_code": "XX"}, "State/UT"),
])
def test_onboarding_validation(fresh_db, over, msg):
    with pytest.raises(users.ValidationError, match=msg):
        users.submit_onboarding("u-x", "x@example.org", form(**over), LOCAL)


def test_testland_absent_in_production():
    from services import states
    prod = config.load_settings({"APP_ENV": "production"})
    assert "TL" not in dict(states.available_states(prod))
    assert "TL" in dict(states.available_states(LOCAL))
    assert len(states.available_states(prod)) == 36


def test_non_admin_cannot_manage_users(fresh_db):
    with pytest.raises(PermissionDenied):
        users.pending_requests(actor("analyst"))
