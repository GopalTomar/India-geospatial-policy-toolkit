"""WS-H: gap identification, selection, legal review flag and data requests."""
import pytest

from core import questionnaire as Q
from services import data_requests as DR
from services import gaps as G
from services import scoring as S

q = Q.get()
GR = G.rules()


def ans(**kw):
    a = Q.AnswerSet()
    for k, v in kw.items():
        a.answers[k[1:].replace("_", ".")] = Q.Answer("answered", v)
    return a


def ev(item, status="documented_unverified"):
    return {"item_id": item, "row_key": "", "evidence_type": "Government Order", "date": None,
            "effective_status": status}


def by_code(gaps):
    return {g.code: g for g in gaps}


def test_rules_cover_items_and_wording():
    assert G.SELECTION_PROMPT == "Would you like to address this gap in the current policy?"
    assert G.LEGAL_REVIEW_NOTE == ("Choosing not to address this gap does not remove the "
                                   "obligation or establish compliance.")
    assert "pending" in GR.status
    for item_id in GR.items:
        assert q.items[item_id].scored  # gaps only on scored items
    # every scored item without a rule is deliberately listed as raising no gap
    no_rule = {i for i in q.order if q.items[i].scored and i not in GR.items}
    assert no_rule == {"1.4", "4.2"} == set(GR.no_gap_items)


@pytest.mark.parametrize("answers,code,expected", [
    ({"i1_1": "No agency or cell exists"}, "G1.1", "reported_absence"),
    ({"i1_1": "Formally designated agency or cell exists"}, "G1.1", None),
    ({"i1_6": "Informal or ad hoc"}, "G1.6", "reported_absence"),
    ({"i1_6": "Formal statewide mechanism"}, "G1.6", None),
    ({"i2_1": ["None"]}, "G2.1", "reported_absence"),
    ({"i2_1": ["Infrastructure under development"]}, "G2.1", "reported_absence"),
    ({"i2_1": ["Infrastructure under development", "Department-specific GIS portals"]},
     "G2.1", None),
    ({"i5_5": "National requirements relied upon"}, "G5.5", None),
    ({"i5_5": "Draft safeguards"}, "G5.5", "reported_absence"),
])
def test_absence_rules(answers, code, expected):
    g = by_code(G.compute_gaps(q, GR, ans(**answers), [])).get(code)
    assert (g.status if g else None) == expected


def test_partial_arrangements_raise_no_gap_but_missing_functions_do():
    a = ans(i1_1="Formally designated agency or cell exists",
            i1_2=["Policy formulation", "Interdepartmental coordination"])
    g = by_code(G.compute_gaps(q, GR, a, []))["G1.2"]
    assert g.detail == "Not in place: Data management and sharing; Technical standards"
    a.answers["1.2"] = Q.Answer("answered", ["Interdepartmental coordination",
                                             "Data management and sharing",
                                             "Technical standards"])
    assert "G1.2" not in by_code(G.compute_gaps(q, GR, a, []))


def test_identified_vs_reported_absence():
    a = ans(i1_7="No", i1_6="Informal or ad hoc")
    assert by_code(G.compute_gaps(q, GR, a, [ev("1.7")]))["G1.7"].status == "identified"
    assert by_code(G.compute_gaps(q, GR, a, [ev("1.7", "self_declared")]))["G1.7"].status == \
        "reported_absence"


def test_dnk_is_data_required_and_na_excluded():
    a = Q.AnswerSet()
    a.answers["1.1"] = Q.Answer("do_not_know")
    a.answers["2.3"] = Q.Answer("not_applicable", na_justification="x")
    gaps = by_code(G.compute_gaps(q, GR, a, []))
    assert gaps["G1.1"].status == "data_required" and gaps["G1.1"].severity is None
    assert gaps["G2.3"].status == "excluded"
    assert not gaps["G1.1"].needs_decision and not gaps["G2.3"].needs_decision


def test_table_row_gaps():
    a = Q.AnswerSet()
    a.rows["2.5"] = {
        "base_maps": Q.Answer("answered", {"availability": "Unavailable"}),
        "administrative_boundaries": Q.Answer("answered", {
            "availability": "Available", "coverage": "Statewide",
            "digitisation": "Fully digital", "currency": "Overdue"}),
        "hydrography_water_bodies": Q.Answer("answered", {
            "availability": "Available", "currency": "Current against schedule"}),
        "elevation_and_terrain": Q.Answer("do_not_know"),
    }
    gaps = by_code(G.compute_gaps(q, GR, a, []))
    assert gaps["G2.5/base_maps"].severity == "medium"
    assert gaps["G2.5/administrative_boundaries"].severity == "low"
    assert gaps["G2.5/elevation_and_terrain"].status == "data_required"
    assert "G2.5/hydrography_water_bodies" not in gaps


def test_binding_obligation_flag_and_severity():
    gaps = by_code(G.compute_gaps(q, GR, ans(i5_4="None identified", i5_7="None identified"),
                                  []))
    assert gaps["G5.4"].binding and gaps["G5.4"].severity == "high"  # R09 DPDP
    assert "R09" in gaps["G5.4"].requirement_ids
    assert not gaps["G5.7"].binding and gaps["G5.7"].severity == "medium"


def test_gap_selection_never_changes_scores(people):
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "No agency or cell exists")
    A.save_answer(rep, aid, "5.4", "answered", "None identified")
    before = S.score_assessment(rep, aid)
    rpt = G.report(rep, aid)
    assert {g.code for g in rpt.awaiting_decision} >= {"G1.1", "G5.4"}
    G.select_gap(rep, aid, "G1.1", "", True, "Address in this policy")
    G.select_gap(rep, aid, "G5.4", "", False)
    after = S.score_assessment(rep, aid)
    assert before == after
    rpt = G.report(rep, aid)
    assert [g.code for g in rpt.selected] == ["G1.1"]
    assert [g.code for g in rpt.not_selected] == ["G5.4"]
    assert [g.code for g in rpt.for_legal_review] == ["G5.4"]  # binding, even when not selected
    assert G.selection_label(rpt.not_selected[0]) == "Not selected"
    # gap status itself is unchanged by selection
    assert {g.code: g.status for g in rpt.gaps}["G5.4"] == "reported_absence"


def test_only_the_state_representative_selects(people):
    from services import assessments as A
    from services.authz import PermissionDenied
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered", "No agency or cell exists")
    for who in ("ana", "rev", "view", "adm"):
        with pytest.raises(PermissionDenied):
            G.select_gap(people[who], aid, "G1.1", "", True)
    with pytest.raises(ValueError, match="not open"):
        G.select_gap(people["rep"], aid, "G9.9", "", True)


def test_selection_change_invalidates_confirmation(people):
    from core.database import session_scope
    from core.models import AssessmentVersion, utcnow
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered", "No agency or cell exists")
    with session_scope() as s:
        s.add(AssessmentVersion(assessment_id=aid, version_no=1, content_hash="x" * 64,
                                label="FINAL DRAFT — not an approved policy",
                                confirmed_by="rep", confirmed_at=utcnow()))
    G.select_gap(people["rep"], aid, "G1.1", "", True)
    with session_scope() as s:
        v = s.query(AssessmentVersion).filter_by(assessment_id=aid).one()
        assert v.invalidated_at is not None and "G1.1" in v.invalidated_reason


def test_data_requests():
    a = Q.AnswerSet()
    a.answers["1.4"] = Q.Answer("do_not_know")
    a.answers["1.1"] = Q.Answer("answered", "Formally designated agency or cell exists")
    a.answers["4.1"] = Q.Answer("answered", "Selected departments")
    a.rows["4.2"] = {"agriculture": Q.Answer("answered", {"adequacy": "Insufficient"})}
    reqs = {(r.item_id, r.row_key): r for r in DR.compute(q, a)}
    assert reqs[("1.4", "")].reason == "Answered 'Do not know'"
    assert reqs[("1.5", "")].reason == "to be asked once 1.4 is answered"
    assert reqs[("4.2", "agriculture")].reason.startswith("Headcount not recorded")
    assert reqs[("1.2", "")].reason == "Not yet answered"
    assert ("1.1", "") not in reqs
    p = reqs[("1.4", "")].placeholder
    assert p.startswith("[DATA REQUIRED: 1.4 – ") and p.endswith("]")
    assert "Agriculture" in reqs[("4.2", "agriculture")].placeholder


def test_data_request_sync(people):
    from core.database import session_scope
    from core.models import DataRequest
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.4", "do_not_know")
    DR.sync(people["rep"], aid)
    with session_scope() as s:
        d = s.query(DataRequest).filter_by(assessment_id=aid, item_id="1.4").one()
        assert (d.status, d.reason) == ("open", "Answered 'Do not know'")
    A.save_answer(people["rep"], aid, "1.4", "answered", "No")
    DR.sync(people["rep"], aid)
    with session_scope() as s:
        d = s.query(DataRequest).filter_by(assessment_id=aid, item_id="1.4").one()
        assert d.status == "closed"


from tests.test_questionnaire_v2 import people
