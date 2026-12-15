"""WS-F: evidence verification, return, expiry and disputes."""
from datetime import date, timedelta

import pytest

from core.database import session_scope
from core.models import Dispute, Evidence, User
from services import assessments as A
from services import evidence as E
from services.authz import PermissionDenied
from tests.test_questionnaire_v2 import LOCAL, _pdf, people  # noqa: F401  (fixture)


@pytest.fixture
def setup(people):
    aid = A.create_assessment(people["ana"], "TL")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "Formally designated agency or cell exists")
    go = E.add_evidence(rep, aid, "1.1", "Government Order", title="G.O. TL-1 (fictional)",
                        url="https://example.org/tl/go1.pdf")
    web = E.add_evidence(rep, aid, "1.1", "Official web page",
                         url="https://example.org/tl/cell")
    sd = E.add_evidence(rep, aid, "1.1", "Self-declared")
    return people, aid, {"go": go, "web": web, "sd": sd}


def _status(people, aid, eid):
    return next(e for e in E.list_evidence(people["rev"], aid) if e["id"] == eid)


def test_queue_and_verify_confidence(setup):
    people, aid, ev = setup
    q = E.review_queue(people["rev"])
    assert {e["id"] for e in q} == set(ev.values())
    assert E.verify(people["rev"], ev["go"])["confidence"] == "H"
    assert E.verify(people["rev"], ev["web"])["confidence"] == "M"
    v = _status(people, aid, ev["go"])
    assert v["status"] == "verified" and v["verified_by"] == "rev"
    assert v["review_by"] == date.today() + timedelta(days=365)
    assert {e["id"] for e in E.review_queue(people["rev"])} == {ev["sd"]}
    with pytest.raises(E.EvidenceError, match="Only unverified"):
        E.verify(people["rev"], ev["go"])


def test_self_declared_cannot_be_verified_but_can_be_returned(setup):
    people, aid, ev = setup
    with pytest.raises(E.EvidenceError, match="no document or link"):
        E.verify(people["rev"], ev["sd"])
    with pytest.raises(E.EvidenceError, match="what is missing"):
        E.return_evidence(people["rev"], ev["sd"], " ")
    E.return_evidence(people["rev"], ev["sd"], "Please attach the constitution order.")
    r = _status(people, aid, ev["sd"])
    assert r["effective_status"] == "returned" and E.quality_weight("returned") == 0
    assert ev["sd"] not in {e["id"] for e in E.review_queue(people["rev"])}
    with pytest.raises(E.EvidenceError, match="returned"):
        E.verify(people["rev"], ev["sd"])


def test_only_reviewers_in_scope_and_never_own_submission(setup):
    people, aid, ev = setup
    for who in ("rep", "view", "ana", "adm"):
        with pytest.raises(PermissionDenied):
            E.verify(people[who], ev["go"])
        with pytest.raises(PermissionDenied):
            E.review_queue(people[who])
    # a reviewer who had submitted the evidence (e.g. after a role change) cannot verify it
    with session_scope() as s:
        s.get(Evidence, ev["web"]).submitted_by = "rev"
    with pytest.raises(PermissionDenied, match="you submitted"):
        E.verify(people["rev"], ev["web"])
    # reviewer of another State sees nothing and cannot act
    with session_scope() as s:
        s.get(User, "rev").scope_states = ["MH"]
    from services import users
    other = users.actor_for(users.get_user("rev"))
    assert E.review_queue(other) == []
    with pytest.raises(PermissionDenied):
        E.verify(other, ev["go"])


def test_quality_weights_and_expiry():
    assert [E.quality_weight(s) for s in ("verified", "documented_unverified",
                                          "self_declared", "disputed", "expired", None)] == \
        [1.0, 0.75, 0.4, 0.0, 0.0, 0.0]
    e = {"status": "verified", "review_by": date(2026, 1, 1), "returned_at": None}
    assert E.effective_status(e, today=date(2026, 1, 2)) == "expired"
    assert E.effective_status(e, today=date(2025, 12, 31)) == "verified"
    assert E.effective_status(e, today=date(2025, 12, 31), disputed=True) == "disputed"


def test_expired_listed_for_refresh(setup):
    people, aid, ev = setup
    E.verify(people["rev"], ev["go"])
    later = date.today() + timedelta(days=400)
    assert [e["id"] for e in E.due_for_refresh(people["rev"], aid, today=later)] == \
        sorted(ev.values())  # every accepted record carries a 12-month review date


def test_answer_change_resets_verification(setup):
    people, aid, ev = setup
    E.verify(people["rev"], ev["go"])
    A.save_answer(people["rep"], aid, "1.1", "answered", "Formally designated agency or cell exists",
                  text="Name added")  # same value: verification kept
    assert _status(people, aid, ev["go"])["status"] == "verified"
    A.save_answer(people["rep"], aid, "1.1", "answered", "Proposed or under establishment")
    r = _status(people, aid, ev["go"])
    assert r["status"] == "documented_unverified" and r["verified_by"] is None


def test_disputes_never_overwrite_and_are_resolved_by_reviewer(people):
    aid = A.create_assessment(people["ana"], "TL")
    r1 = A.save_answer(people["rep"], aid, "1.6", "answered", "Informal or ad hoc")
    r2 = A.save_answer(people["rep2"], aid, "1.6", "answered", "Formal statewide mechanism")
    ds = A.list_disputes(people["rev"], aid)
    assert len(ds) == 1 and {r["id"] for r in ds[0]["responses"]} == {r1, r2}
    assert A.answer_set(people["rev"], aid).answers["1.6"].state == "disputed"
    E.add_evidence(people["rep"], aid, "1.6", "Self-declared")
    assert all(e["effective_status"] == "disputed" for e in E.list_evidence(people["rev"], aid))
    with pytest.raises(PermissionDenied):
        A.resolve_dispute(people["rep"], ds[0]["id"], r1, "mine")
    with pytest.raises(ValueError, match="why"):
        A.resolve_dispute(people["rev"], ds[0]["id"], r1, "")
    A.resolve_dispute(people["rev"], ds[0]["id"], r2, "Committee order seen.")
    assert A.answer_set(people["rep"], aid).answers["1.6"].value == "Formal statewide mechanism"
    assert A.list_disputes(people["rev"], aid) == []
    # both answers are still stored
    with session_scope() as s:
        assert s.get(Dispute, ds[0]["id"]).resolved_by == "rev"
    # a later change re-opens the disagreement
    A.save_answer(people["rep"], aid, "1.6", "answered", "Formal, between selected departments")
    assert A.answer_set(people["rev"], aid).answers["1.6"].state == "disputed"
    assert len(A.list_disputes(people["rev"], aid)) == 1
    # respondents converging closes it automatically
    A.save_answer(people["rep"], aid, "1.6", "answered", "Formal statewide mechanism")
    assert A.list_disputes(people["rev"], aid) == []
    assert A.list_disputes(people["rev"], aid, status="agreed")


def test_table_row_dispute(people):
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.8", "answered", {"basis": "Formally assigned"},
                  row_key="security")
    A.save_answer(people["rep2"], aid, "1.8", "answered", {"basis": "Unassigned"},
                  row_key="security")
    A.save_answer(people["rep2"], aid, "1.8", "answered", {"basis": "Unassigned"},
                  row_key="quality_assurance")
    rows = A.answer_set(people["rev"], aid).rows["1.8"]
    assert rows["security"].state == "disputed" and rows["quality_assurance"].state == "answered"
    assert A.disputed_items(aid) == {("1.8", "security")}


def test_dispute_resolution_does_not_depend_on_clock_resolution(people, monkeypatch):
    """A change saved in the same clock tick as the resolution must still reopen it."""
    from datetime import UTC, datetime

    from services import assessments as svc
    frozen = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(svc, "utcnow", lambda: frozen)
    aid = A.create_assessment(people["ana"], "TL")
    r1 = A.save_answer(people["rep"], aid, "1.6", "answered", "Informal or ad hoc")
    A.save_answer(people["rep2"], aid, "1.6", "answered", "Formal statewide mechanism")
    d = A.list_disputes(people["rev"], aid)[0]
    A.resolve_dispute(people["rev"], d["id"], r1, "Minutes seen (fictional).")
    # an identical re-save keeps the resolution
    A.save_answer(people["rep"], aid, "1.6", "answered", "Informal or ad hoc")
    assert A.answer_set(people["rev"], aid).answers["1.6"].value == "Informal or ad hoc"
    # a real change at the same instant reopens it
    A.save_answer(people["rep2"], aid, "1.6", "answered", "Formal, between selected departments")
    assert A.answer_set(people["rev"], aid).answers["1.6"].state == "disputed"
    assert len(A.list_disputes(people["rev"], aid)) == 1
