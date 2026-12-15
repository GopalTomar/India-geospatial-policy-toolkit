"""WS-I: legal and regulatory alignment register."""
from datetime import date

import pytest

from core import content
from core import questionnaire as Q
from services import gaps as G
from services import legal_register as L
from services import scoring as S
from tests.test_questionnaire_v2 import people  # noqa: F401

q = Q.get()
R = content.requirements()


def ev(item, status="documented_unverified", excerpt=None, id_=1):
    return {"id": id_, "item_id": item, "row_key": "", "evidence_type": "Government Order",
            "date": None, "effective_status": status, "excerpt": excerpt}


def proposal(req_id, answers, evidence=()):
    evidence = list(evidence)
    rep = S.compute(q, S.rubric(), answers, evidence)
    gaps = G.compute_gaps(q, G.rules(), answers, evidence)
    return L.propose(R[req_id], q, answers, rep, gaps, evidence)


def single(item, value, state="answered"):
    a = Q.AnswerSet()
    a.answers[item] = Q.Answer(state, value)
    return a


def test_sources_and_requirements_follow_appendix_a():
    srcs = content.sources()
    assert len(srcs) == 15 and all(s.checked_on == date(2026, 12, 8) for s in srcs.values())
    assert all(s.url.startswith("https://") for s in srcs.values())
    assert sorted(R) == [f"R{i:02d}" for i in range(1, 13)]
    assert all(r.clause_ref is None for r in R.values())  # until a person reads the text
    assert {k for k, r in R.items() if r.binding} == {"R05", "R06", "R09", "R10"}
    ids = {b["id"] for b in content.best_practice_sources()}
    assert ids.isdisjoint(srcs)  # best-practice precedents are never State evidence sources


@pytest.mark.parametrize("answers,evidence,expected", [
    (Q.AnswerSet(), [], "Insufficient evidence"),
    (single("2.4", None, "do_not_know"), [], "Insufficient evidence"),
    (single("2.4", "No"), [], "Not addressed"),
    (single("2.4", "Yes, statewide"), [], "Insufficient evidence"),
    (single("2.4", "Yes, statewide"), [ev("2.4", "self_declared", "x")], "Insufficient evidence"),
    (single("2.4", "Yes, statewide"), [ev("2.4")], "Insufficient evidence"),  # not quoted
    (single("2.4", "Yes, statewide"), [ev("2.4", excerpt="Catalogue rule 3")], "Aligned"),
    (single("2.4", "Yes, selected departmental catalogues"), [ev("2.4")], "Partially aligned"),
    (single("2.4", None, "not_applicable"), [], "Insufficient evidence"),
])
def test_engine_proposals(answers, evidence, expected):
    assert proposal("R12", answers, evidence).status == expected


def test_mixed_absence_is_partial_and_quote_is_carried():
    a = single("2.3", "Yes, statewide")
    a.answers["2.4"] = Q.Answer("answered", "No")
    p = proposal("R04", a, [ev("2.3", "verified", "Standards order")])
    # 3.4 is hidden without platforms in the 2.2 register: 2.3 in place, 2.4 absent
    assert [f.finding for f in p.findings] == ["full", "absent", "hidden"]
    assert p.status == "Partially aligned"
    assert p.quoted_state_text == "2.3: “Standards order”"


def test_register_service(people):  # noqa: F811
    from services import assessments as A
    from services import evidence as E
    from services.authz import PermissionDenied
    aid = A.create_assessment(people["ana"], "TL")
    rep, rev = people["rep"], people["rev"]
    A.save_answer(rep, aid, "2.4", "answered", "Yes, statewide")
    E.add_evidence(rep, aid, "2.4", "Official web page", title="Testland catalogue (fictional)",
                   url="https://example.org/catalogue", excerpt="All datasets are catalogued")
    reg = L.register(rev, aid)
    assert sum(reg.counts.values()) == 12 and set(reg.counts) == set(L.STATUSES)
    assert reg.disclaimer == ("This matrix is an analytical aid, not a legal opinion; confirm "
                              "with the State Law Department.")
    r12 = next(r for r in reg.rows if r.requirement.id == "R12")
    assert r12.proposal.status == "Aligned" and not r12.confirmed
    assert r12 in reg.unresolved
    # binding requirements not aligned go to legal review
    assert {r.requirement.id for r in reg.for_legal_review} == {"R05", "R06", "R09", "R10"}
    # only reviewers set statuses
    for who in ("rep", "ana", "view", "adm"):
        with pytest.raises(PermissionDenied):
            L.set_status(people[who], aid, "R12", "Aligned")
    with pytest.raises(ValueError, match="engine only"):
        L.set_status(rev, aid, "R01", "Not addressed")
    with pytest.raises(ValueError, match="both"):
        L.set_status(rev, aid, "R12", "Conflicting", quoted_state_text="a")
    with pytest.raises(ValueError, match="reason"):
        L.set_status(rev, aid, "R12", "Not applicable")
    with pytest.raises(ValueError, match="quoted"):
        L.set_status(rev, aid, "R11", "Aligned", reason="x")
    L.set_status(rev, aid, "R12", "Aligned")
    L.set_status(rev, aid, "R10", "Conflicting", quoted_state_text="State text (fictional)",
                 quoted_national_text="National text")
    reg = L.register(rev, aid)
    by = {r.requirement.id: r for r in reg.rows}
    assert by["R12"].confirmed and by["R12"].display_status == "Aligned"
    assert by["R10"].display_status == "Conflicting" and by["R10"] in reg.for_legal_review
    assert by["R12"] not in reg.unresolved and by["R10"] in reg.unresolved
    # inputs change -> the engine proposal changes -> confirmation of R12 no longer holds
    A.save_answer(rep, aid, "2.4", "answered", "No")
    by = {r.requirement.id: r for r in L.register(rev, aid).rows}
    assert by["R12"].proposal.status == "Not addressed" and not by["R12"].confirmed
    assert by["R12"].stale_confirmation
    assert by["R10"].display_status == "Conflicting"  # reviewer-only status is kept


def test_set_status_invalidates_confirmation(people):  # noqa: F811
    from core.database import session_scope
    from core.models import AssessmentVersion, utcnow
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    with session_scope() as s:
        s.add(AssessmentVersion(assessment_id=aid, version_no=1, content_hash="y" * 64,
                                label="FINAL DRAFT — not an approved policy",
                                confirmed_by="rep", confirmed_at=utcnow()))
    L.set_status(people["rev"], aid, "R07", "Not applicable", reason="Testing")
    with session_scope() as s:
        assert s.query(AssessmentVersion).one().invalidated_at is not None


def test_no_percentage_and_staleness():
    import inspect
    src = inspect.getsource(L)
    assert "%" not in src.replace("%g", "")  # no percentage score anywhere in the register
    assert L.stale_sources(date(2027, 6, 1)) == []  # 175 days
    assert len(L.stale_sources(date(2027, 6, 10))) == 15  # > 180 days
    assert [s.id for s in L.stale_sources(date(2027, 6, 10), ["DPDP2023"])] == ["DPDP2023"]
