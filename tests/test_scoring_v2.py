"""WS-G: rubric-driven scoring, claimed vs evidenced, thresholds and tiers."""
import pytest

from core import questionnaire as Q
from services import scoring as S

q = Q.get()
R = S.rubric()


def ans(**kw):
    a = Q.AnswerSet()
    for k, v in kw.items():
        a.answers[k[1:].replace("_", ".")] = Q.Answer("answered", v)
    return a


def ev(item, status="verified", etype="Government Order", date=None):
    return {"item_id": item, "row_key": "", "evidence_type": etype, "date": date,
            "effective_status": status}


def item(report, i):
    return report.items[i]


def test_rubric_matches_questionnaire_and_is_labelled_pending():
    assert R.version == "rubric_v1" and "pending" in R.status
    assert (R.coverage_threshold, R.quality_threshold) == (0.70, 0.60)
    assert [t for t, _ in R.tiers] == ["Emerging", "Developing", "Advanced"]
    not_scored = {i for i, r in R.items.items() if r["method"] == "not_scored"}
    assert not_scored == {"1.9", "2.8", "3.8", "4.8", "5.9", "6.8", "2.2", "3.2", "6.3"}


@pytest.mark.parametrize("item_id,value,score", [
    ("1.1", "No agency or cell exists", 0), ("1.1", "Proposed or under establishment", 4 / 3),
    ("1.1", "Formally designated agency or cell exists", 4),
    ("1.4", "No", 0), ("1.4", "Only sector-specific policies exist", 1),
    ("1.4", "Yes, adopted and being implemented", 4),
    ("1.7", "Partially", 2), ("5.1", "National framework relied upon", 2.4),
    ("5.8", "Both", 4), ("3.4", "Manual exchange", 4 / 3),
])
def test_ordinal(item_id, value, score):
    a = ans()
    a.answers[item_id] = Q.Answer("answered", value)
    # make triggers real so the item is shown
    a.answers.setdefault("1.6", Q.Answer("answered", "Informal or ad hoc"))
    if item_id == "3.4":
        a.answers["2.1"] = Q.Answer("answered", ["Department-specific GIS portals"])
        a.rows["2.2"] = {f"r-{n}": Q.Answer("answered", {"status": "Pilot"}) for n in range(2)}
    r = S.compute(q, R, a, [ev(item_id)])
    assert item(r, item_id).score == pytest.approx(score)


def test_count_and_gate_on_binding_directions():
    base = dict(i1_1="Formally designated agency or cell exists")
    a = ans(**base, i1_2=["Policy formulation", "Binding directions where legally authorised"])
    no_basis = S.compute(q, R, a, [ev("1.2", "self_declared", "Self-declared")])
    assert item(no_basis, "1.2").score == pytest.approx(4 * 1 / 8)
    assert "evidence" in item(no_basis, "1.2").note
    with_basis = S.compute(q, R, a, [ev("1.2", "documented_unverified", "Act")])
    assert item(with_basis, "1.2").score == pytest.approx(4 * 2 / 8)
    none = S.compute(q, R, ans(**base, i1_2=["No expressly defined powers"]), [])
    assert item(none, "1.2").score == 0


def test_tested_dr_needs_dated_evidence():
    a = ans(i2_1=["Centralised state GIS portal"], i3_3=["Backup", "Tested disaster recovery"])
    a.rows["2.2"] = {"r-1": Q.Answer("answered", {"status": "Operational statewide"})}
    assert item(S.compute(q, R, a, [ev("3.3", date=None)]), "3.3").score == \
        pytest.approx(4 / 6)
    from datetime import date
    assert item(S.compute(q, R, a, [ev("3.3", date=date(2026, 3, 1))]), "3.3").score == \
        pytest.approx(8 / 6)


def test_highest_and_verified_top():
    a = ans(i2_1=["Department-specific GIS portals", "Centralised state GIS portal"])
    assert item(S.compute(q, R, a, []), "2.1").score == 3
    c = ans(i3_7=["CORS correction services", "RTK/PPK surveying"])
    assert item(S.compute(q, R, c, [ev("3.7", "documented_unverified")]), "3.7").score == 3
    assert item(S.compute(q, R, c, [ev("3.7", "verified")]), "3.7").score == 4


def test_top_score_caps_without_verification():
    a = ans(i2_3="Yes, statewide")
    assert item(S.compute(q, R, a, [ev("2.3", "documented_unverified")]), "2.3").score == 3
    assert item(S.compute(q, R, a, [ev("2.3", "verified")]), "2.3").score == 4


def test_tables():
    a = ans()
    a.rows["2.5"] = {
        "base_maps": Q.Answer("answered", {"availability": "Available", "coverage": "Statewide",
                                           "digitisation": "Fully digital",
                                           "currency": "Current against schedule"}),
        "administrative_boundaries": Q.Answer("answered", {"availability": "In development"}),
        "land_parcels_cadastral_data": Q.Answer("answered", {"availability": "Available",
                                                              "coverage": "Pilot only"}),
        "elevation_and_terrain": Q.Answer("do_not_know"),
    }
    r = item(S.compute(q, R, a, []), "2.5")
    assert r.score == pytest.approx((4 + 1) / 2)  # incomplete Available row not scored
    a.rows["3.6"] = {"citizens": Q.Answer("answered", {"status": "Operational",
                                                       "adequate_for_needs": "Mostly"}),
                     "researchers": Q.Answer("answered", {"status": "Planned"})}
    assert item(S.compute(q, R, a, []), "3.6").score == pytest.approx((4 + 1) / 2)
    a.answers["4.1"] = Q.Answer("answered", "Selected departments")
    a.rows["4.2"] = {"agriculture": Q.Answer("answered", {"trained_staff_number": 12})}
    assert item(S.compute(q, R, a, []), "4.2").state == "unanswered"  # headcount not scored


def test_excluded_never_zero():
    a = ans(i1_6="Informal or ad hoc", i5_4="Not applicable (explain)")
    a.answers["1.7"] = Q.Answer("not_applicable", na_justification="Single department")
    a.answers["1.4"] = Q.Answer("do_not_know")
    r = S.compute(q, R, a, [])
    assert item(r, "1.7").state == "excluded" and item(r, "5.4").state == "excluded"
    assert item(r, "1.4").state == "unanswered" and item(r, "1.4").score is None
    d1 = r.dimensions[1]
    # 1.1, 1.4, 1.6, 1.8 are counted (1.7 excluded; 1.2/1.3/1.5 not asked); one is scored
    assert (d1.scorable, d1.answered) == (4, 1)
    assert set(d1.missing_items) == {"1.1", "1.4", "1.8"}


def _complete(evidence_status):
    """Answer every visible scorable item at the top of its ladder, with evidence."""
    a = Q.AnswerSet()
    for item_id in q.order:
        it, rule = q.items[item_id], R.items[item_id]
        if rule["method"] == "ordinal":
            a.answers[item_id] = Q.Answer("answered", rule["ladder"][-1])
        elif rule["method"] in ("count", "highest"):
            opts = [o for o in it.options if o != rule.get("none_option")
                    and rule.get("scores", {}).get(o, 1) > 0]
            a.answers[item_id] = Q.Answer("answered", opts)
        elif rule["method"] == "table":
            rr = rule["row_rule"]
            if it.table.register:
                continue
            for row in it.table.rows:
                if rr.get("kind") == "foundational_dataset":
                    v = {"availability": "Available", "coverage": "Statewide",
                         "digitisation": "Fully digital", "currency": "Current against schedule"}
                elif rr.get("kind") == "status_plus_adequacy":
                    v = {"status": "Operational", "adequate_for_needs": "Fully"}
                else:
                    v = {rr["column"]: max(rr["scores"], key=rr["scores"].get)}
                a.rows.setdefault(item_id, {})[row.key] = Q.Answer("answered", v)
    a.answers["2.1"] = Q.Answer("answered", ["State-level Spatial Data Infrastructure (SDI)"])
    a.rows["2.2"] = {f"r-{n}": Q.Answer("answered", {"status": "Operational statewide"})
                     for n in range(2)}
    a.answers["5.4"] = Q.Answer("answered", "Statewide safeguards")
    evs = [ev(i, evidence_status, "Act", date=__import__("datetime").date(2026, 1, 1))
           for i in q.order]
    return a, evs


def test_full_verified_assessment_is_advanced():
    a, evs = _complete("verified")
    r = S.compute(q, R, a, evs)
    assert r.claimed_composite == pytest.approx(100) == r.evidenced_composite
    assert r.tier == "Advanced" and r.tier_status == "published"
    assert all(d.status == "published" and d.coverage == 1 for d in r.dimensions.values())


def test_self_declared_cannot_reach_a_tier():
    a, _ = _complete("self_declared")
    r = S.compute(q, R, a, [])
    assert r.claimed_composite > 90
    assert r.evidenced_composite is None and r.tier is None
    assert r.tier_status == "provisional"
    assert all(d.evidence_quality == pytest.approx(0.4) for d in r.dimensions.values())


def test_documented_is_counted_as_evidenced():
    a, evs = _complete("documented_unverified")
    r = S.compute(q, R, a, evs)
    assert all(d.evidence_quality == pytest.approx(0.75) for d in r.dimensions.values())
    assert r.tier_status == "published"


def test_low_coverage_is_insufficient():
    a = ans(i1_1="Formally designated agency or cell exists")
    r = S.compute(q, R, a, [ev("1.1")])
    assert r.dimensions[1].status == "insufficient"
    assert r.tier is None and r.tier_status == "insufficient evidence"


def test_expired_and_disputed_weigh_zero():
    a = ans(i1_1="Formally designated agency or cell exists")
    assert item(S.compute(q, R, a, [ev("1.1", "expired")]), "1.1").weight == 0
    assert not item(S.compute(q, R, a, [ev("1.1", "expired")]), "1.1").evidenced
    # returned evidence is ignored: the answer is a statement only
    assert item(S.compute(q, R, a, [ev("1.1", "returned")]), "1.1").evidence_status == \
        "self_declared"
    a.answers["1.6"] = Q.Answer("disputed")
    assert item(S.compute(q, R, a, []), "1.6").state == "unanswered"


def test_tier_cut_offs():
    assert [S.tier_for(x, R) for x in (0, 39.9, 40, 69.9, 70, 100)] == \
        ["Emerging", "Emerging", "Developing", "Developing", "Advanced", "Advanced"]


def test_scores_ignore_gap_selection():
    import inspect
    params = inspect.signature(S.compute).parameters
    assert list(params) == ["q", "r", "answers", "evidence"]
    src = inspect.getsource(S)
    for forbidden in ("GapSelection", "gap_selections", "services.gaps", "import gaps"):
        assert forbidden not in src


def test_rubric_validation_catches_mistakes(tmp_path):
    import yaml
    raw = yaml.safe_load(S.RUBRIC_FILE.read_text(encoding="utf-8"))
    raw["items"]["1.1"]["ladder"] = raw["items"]["1.1"]["ladder"][:-1]
    p = tmp_path / "r.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="ladder"):
        S.load_rubric(p)


def test_service_entry_point(people):  # noqa: F811
    from services import assessments as A
    from services import evidence as E
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered",
                  "Formally designated agency or cell exists")
    e = E.add_evidence(people["rep"], aid, "1.1", "Government Order",
                       url="https://example.org/tl/go")
    E.verify(people["rev"], e)
    r = S.score_assessment(people["view"], aid)
    assert r.items["1.1"].evidence_status == "verified" and r.items["1.1"].score == 4
    from services.authz import PermissionDenied
    from services import users
    from tests.test_questionnaire_v2 import LOCAL
    from services import states
    other = next(c for c, _ in states.available_states(LOCAL) if c != "TL")
    f = users.OnboardingForm("X", "Officer", "Dept", None, other, "Research", None,
                             "state_representative", True)
    users.submit_onboarding("mh", "mh@example.org", f, LOCAL)
    users.decide(people["adm"], "mh", True)
    with pytest.raises(PermissionDenied):
        S.score_assessment(users.actor_for(users.get_user("mh")), aid)


from tests.test_questionnaire_v2 import people  # noqa: E402,F401
