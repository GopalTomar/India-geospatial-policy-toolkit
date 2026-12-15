"""WS-D: usage tracking, admin queries, privacy actions and backup."""
import io
import json
import zipfile
from datetime import date, timedelta

import pytest
from sqlalchemy import select

import config
from core.database import session_scope
from core.models import SessionLog, UsageEvent, User, utcnow
from services import admin, authz, backup, telemetry, users

LOCAL = config.load_settings({"APP_ENV": "local", "ADMIN_EMAILS": "admin@example.org",
                              "PRIVACY_NOTICE_VERSION": "v1-test"})


@pytest.mark.parametrize("ip,expected", [
    ("203.0.113.57", "203.0.113.0"),
    ("2001:db8:abcd:12:3456::1", "2001:db8:abcd::"),
    ("", None), (None, None), ("not-an-ip", None),
])
def test_ip_truncation(ip, expected):
    assert telemetry.truncate_ip(ip) == expected


def test_client_ip_prefers_first_forwarded_for():
    assert telemetry.client_ip({"X-Forwarded-For": "198.51.100.7, 10.0.0.1"}, "10.0.0.9") \
        == "198.51.100.7"
    assert telemetry.client_ip({}, "10.0.0.9") == "10.0.0.9"
    assert telemetry.client_ip(None, None) is None


def test_request_meta_outside_streamlit_is_null():
    meta = telemetry.request_meta()
    assert meta == {"ip_truncated": None, "user_agent": None} or meta["ip_truncated"] is None


def _setup_users():
    def form(role, state):
        return users.OnboardingForm("Person " + role, "Officer", "Testland Dept", None, state,
                                    "Research", None, role, True)
    a = users.submit_onboarding("adm", "admin@example.org", form("analyst", "OTHER"), LOCAL)
    users.submit_onboarding("rep", "rep.tl@example.org", form("state_representative", "TL"),
                            LOCAL)
    admin_actor = users.actor_for(a)
    users.decide(admin_actor, "rep", True)
    return admin_actor, users.actor_for(users.get_user("rep"))


def test_events_record_who_what_where_but_no_text(fresh_db):
    adm, rep = _setup_users()
    req = {"ip_truncated": "203.0.113.0", "user_agent": "pytest-agent"}
    telemetry.log_event(rep, "item_answered", entity_type="response", entity_id=1,
                        state_code="TL", meta={"item": "1.1"}, request=req)
    for bad in ({"text": "secret answer"}, {"answer": "x"}, {"note": "y" * 200},
                {"nested": {"a": 1}}):
        with pytest.raises(telemetry.TelemetryError):
            telemetry.log_event(rep, "item_answered", meta=bad, request=req)
    with pytest.raises(telemetry.TelemetryError):
        telemetry.log_event(rep, "no_such_event", request=req)
    rows = admin.events(adm, admin.EventFilter(event="item_answered"))
    assert len(rows) == 1
    r = rows[0]
    assert (r["user_id"], r["role"], r["state_code"], r["organisation"]) == \
        ("rep", "state_representative", "TL", "Testland Dept")
    assert r["ip_truncated"] == "203.0.113.0"
    # absent request metadata stays NULL
    telemetry.log_event(rep, "preview_opened", state_code="TL", request={})
    row = admin.events(adm, admin.EventFilter(event="preview_opened"))[0]
    assert row["ip_truncated"] is None and row["user_agent"] is None


def test_approval_events_logged(fresh_db):
    adm, _ = _setup_users()
    assert admin.events(adm, admin.EventFilter(event="access_approved"))


def test_session_start_end_and_purpose(fresh_db):
    adm, rep = _setup_users()
    user = users.get_user("rep")
    sid = telemetry.start_session(user, "Training", {"ip_truncated": None, "user_agent": None})
    telemetry.end_session(sid, "idle")
    telemetry.end_session(sid, "idle")  # idempotent
    with session_scope() as s:
        log = s.get(SessionLog, sid)
        assert log.purpose_confirmed == "Training" and log.end_reason == "idle"
    logins = admin.events(adm, admin.EventFilter(event="login"))
    assert logins[0]["purpose"] == "Training" and logins[0]["user_id"] == "rep"
    summ = admin.summary(adm)
    assert summ["purposes"] == {"Training": 1}
    assert summ["users_by_state"] == {"TL": 1, "Takshashila / Other": 1}
    assert sum(summ["active_users_per_week"].values()) >= 1


def test_filters_and_csv(fresh_db):
    adm, rep = _setup_users()
    telemetry.log_event(rep, "deliverable_exported", state_code="TL", request={})
    f = admin.EventFilter(start=date.today() - timedelta(days=1), end=date.today(),
                          state_code="TL", role="state_representative")
    assert {r["event"] for r in admin.events(adm, f)} == {"deliverable_exported"}
    assert admin.summary(adm, f)["exports_per_state"] == {"TL": 1}
    assert admin.events(adm, admin.EventFilter(state_code="IN-KL")) == []
    csv_text = admin.events_csv(adm, f).decode()
    assert csv_text.splitlines()[0].startswith("at,event,state_code")
    assert "deliverable_exported" in csv_text


def test_admin_only(fresh_db):
    _, rep = _setup_users()
    for fn in (admin.events, admin.summary, admin.database_usage, admin.storage_usage,
               admin.llm_budget_today, admin.last_backup, backup.build_backup):
        with pytest.raises(authz.PermissionDenied):
            fn(rep)
    with pytest.raises(authz.PermissionDenied):
        admin.anonymise_user(rep, "adm")


def test_capacity_gauges_and_budget(fresh_db):
    adm, _ = _setup_users()
    db = admin.database_usage(adm)
    assert db["limit_bytes"] == 500 * 1024 * 1024 and db["level"] in ("ok", "warning", "alert")
    st_ = admin.storage_usage(adm)
    assert st_["used_bytes"] == 0 and st_["level"] == "ok"
    assert admin._level(int(0.75 * 100), 100) == "warning"
    assert admin._level(95, 100) == "alert"
    b = admin.llm_budget_today(adm, LOCAL)
    assert b == {"used": 0, "budget": 80, "remaining": 80, "enabled": False}


def test_anonymise_removes_personal_data(fresh_db):
    adm, rep = _setup_users()
    telemetry.log_event(rep, "preview_opened", state_code="TL",
                        request={"ip_truncated": "203.0.113.0", "user_agent": "ua"})
    admin.anonymise_user(adm, "rep")
    with session_scope() as s:
        u = s.get(User, "rep")
        assert u.email is None and u.full_name == "Deleted user" and u.organisation is None
        assert u.status == "suspended"
        evs = s.scalars(select(UsageEvent).where(UsageEvent.event == "preview_opened")).all()
        assert all(e.user_id is None and e.ip_truncated is None and e.user_agent is None
                   for e in evs)
    with pytest.raises(ValueError):
        admin.anonymise_user(adm, "adm")


def test_purge_respects_retention(fresh_db):
    adm, rep = _setup_users()
    with session_scope() as s:
        s.add(UsageEvent(event="preview_opened", user_id="rep",
                         at=utcnow() - timedelta(days=400), meta={}))
    res = admin.purge_telemetry(adm, LOCAL)
    assert res["usage_events"] == 1
    assert admin.events(adm, admin.EventFilter(event="access_approved"))


def test_backup_zip_contents(fresh_db):
    adm, _ = _setup_users()
    assert admin.last_backup(adm)["reminder"] is True
    data, info = backup.build_backup(adm)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = set(z.namelist())
    assert {"tables/users.json", "tables/users.csv", "storage_manifest.json",
            "README.txt"} <= names
    assert len(json.loads(z.read("tables/users.json"))) == 2
    assert info["table_counts"]["users"] == 2 and len(info["sha256"]) == 64
    assert admin.last_backup(adm)["reminder"] is False


def test_privacy_reacceptance(fresh_db):
    _setup_users()
    user = users.get_user("rep")
    assert not users.needs_privacy_acceptance(user, LOCAL)
    newer = config.load_settings({"APP_ENV": "local", "PRIVACY_NOTICE_VERSION": "v2-test"})
    assert users.needs_privacy_acceptance(user, newer)
    users.accept_privacy("rep", newer)
    assert not users.needs_privacy_acceptance(users.get_user("rep"), newer)


def test_privacy_notice_has_no_invented_contact():
    from pathlib import Path
    text = (Path(config.BASE_DIR) / "docs" / "PRIVACY_NOTICE.md").read_text(encoding="utf-8")
    assert "to be reviewed by Takshashila before launch" in text
    assert "@" not in text  # no email address until Takshashila provides one
