"""WS-L: review workflow, confirmation and invalidation."""
import pytest

from core.database import session_scope
from core.models import UsageEvent
from services import assessments as A
from services import evidence as E
from services import gaps as G
from services import legal_register as L
from services import textguards as T
from services import workflow as W
from services.authz import PermissionDenied
from tests.test_questionnaire_v2 import people  # noqa: F401


@pytest.fixture
def ready(people):  # noqa: F811
    aid = A.create_assessment(people["ana"], "TL")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "No agency or cell exists")
    A.save_answer(rep, aid, "2.3", "answered", "Yes, statewide",
                  text="Testland standards list (fictional)")
    return aid, people


def test_confirm_requires_rep_statement_and_decisions(ready):
    aid, p = ready
    rep = p["rep"]
    st = W.status(rep, aid)
    assert not st.can_confirm and any("G1.1" in b for b in st.blockers)
    with pytest.raises(W.WorkflowError, match="gap decision"):
        W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    G.select_gap(rep, aid, "G1.1", "", True)
    for who in ("ana", "rev", "view", "adm"):
        with pytest.raises(PermissionDenied):
            W.confirm(p[who], aid, W.CONFIRM_TEXT, True)
    with pytest.raises(W.WorkflowError, match="Tick"):
        W.confirm(rep, aid, W.CONFIRM_TEXT, False)
    with pytest.raises(W.WorkflowError, match="Tick"):
        W.confirm(rep, aid, "I confirm.", True)
    assert W.CONFIRM_TEXT == ("I confirm the contents of this toolkit-generated draft. I "
                              "understand this is not formal government approval or adoption.")
    assert W.confirm(rep, aid, W.CONFIRM_TEXT, True) == 1
    st = W.status(rep, aid)
    assert st.confirmed_and_valid and not st.can_confirm
    assert any("already confirmed" in b for b in st.blockers)
    pkg = W.confirmed_package(p["view"], aid)
    assert pkg.label == T.FINAL_LABEL == "FINAL DRAFT — not an approved policy"
    assert pkg.draft.label == T.FINAL_LABEL and pkg.roadmap.label == T.FINAL_LABEL
    assert W.content_hash(pkg) == W.content_hash(W.live_package(aid))
    assert T.check(pkg.draft.full_text()) == []
    preview = W.preview(rep, aid)
    assert preview.label == "DRAFT FOR REVIEW"
    with session_scope() as s:
        events = {e.event for e in s.query(UsageEvent).all()}
    assert {"version_confirmed", "preview_opened"} <= events


def test_input_changes_invalidate_only_when_content_changes(ready):
    aid, p = ready
    rep = p["rep"]
    G.select_gap(rep, aid, "G1.1", "", True)
    W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    # identical re-save and self-declared evidence do not change the content
    A.save_answer(rep, aid, "1.1", "answered", "No agency or cell exists")
    E.add_evidence(rep, aid, "1.1", "Self-declared")
    assert W.versions(rep, aid)[-1].valid
    # a real change does
    A.save_answer(rep, aid, "1.1", "answered", "Proposed or under establishment")
    v = W.versions(rep, aid)[-1]
    assert not v.valid and v.invalidated_reason == "Answer changed (1.1)"
    st = W.status(rep, aid)
    assert not st.confirmed_and_valid
    with session_scope() as s:
        assert s.query(UsageEvent).filter_by(event="confirmation_invalidated").count() == 1
    # the confirmed version stays immutable and reproducible
    old = W.confirmed_package(rep, aid, version_no=1)
    assert old.version_no == 1 and "“No agency or cell exists”" in old.draft.full_text()
    # change summary against version 1
    cs = W.change_summary(rep, aid)
    assert cs.against_version == 1 and cs.changed_items == ["1.1"]
    assert "G1.1" in cs.affected["gaps"] and "INST-01" in cs.affected["clauses"]
    assert "A-INST-01" in cs.affected["actions"] and "R01" in cs.affected["requirements"]
    assert any("Proposed or under establishment" in x for x in cs.paragraphs_added)
    # re-confirm creates version 2
    assert W.confirm(rep, aid, W.CONFIRM_TEXT, True) == 2
    assert [v.version_no for v in W.versions(rep, aid)] == [1, 2]
    assert W.confirmed_package(rep, aid).version_no == 2


def test_selection_and_legal_changes_invalidate(ready):
    aid, p = ready
    rep = p["rep"]
    G.select_gap(rep, aid, "G1.1", "", True)
    W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    G.select_gap(rep, aid, "G1.1", "", False)
    assert W.versions(rep, aid)[-1].invalidated_reason == "Gap selection changed (G1.1)"
    cs = W.change_summary(rep, aid)
    assert cs.gap_changes == ["G1.1: selected → not selected"]
    assert "A-INST-01" in cs.actions_removed
    W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    L.set_status(p["rev"], aid, "R07", "Not applicable", reason="Testing")
    assert W.versions(rep, aid)[-1].invalidated_reason == "Legal register changed (R07)"


def test_evidence_verification_invalidates(ready):
    aid, p = ready
    rep = p["rep"]
    G.select_gap(rep, aid, "G1.1", "", True)
    eid = E.add_evidence(rep, aid, "2.3", "Official web page", title="Testland page (fictional)",
                         url="https://example.org/standards")
    W.confirm(rep, aid, W.CONFIRM_TEXT, True)
    E.verify(p["rev"], eid)
    v = W.versions(rep, aid)[-1]
    assert not v.valid and v.invalidated_reason == "Evidence verified (2.3)"


def test_meter_and_dependency_map(ready):
    aid, p = ready
    st = W.status(p["rep"], aid)
    assert st.meter.answered == 2 and st.meter.documented == 0 and st.meter.verified == 0
    assert st.meter.asked > st.meter.answered
    dm = W.dependency_map()
    assert dm["1.1"]["gaps"] == ["G1.1"] and "INST-01" in dm["1.1"]["clauses"]
    assert "K-INST-01" in dm["1.1"]["kpis"] and "R01" in dm["1.1"]["requirements"]
    assert "PRE-01" in dm["1.4"]["clauses"]  # via the {existing_policy:evidence(1.4)} slot
    with pytest.raises(W.WorkflowError, match="no valid confirmed"):
        W.confirmed_package(p["rep"], aid)
