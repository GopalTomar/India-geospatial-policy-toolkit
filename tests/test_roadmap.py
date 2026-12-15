"""WS-K: Implementation Roadmap."""
from datetime import date

import pytest
import yaml

from core import questionnaire as Q
from services import gaps as G
from services import policy_builder as P
from services import roadmap as R
from services import textguards as T
from tests.test_policy_builder import WHEN, ev, scenario
from tests.test_questionnaire_v2 import people  # noqa: F401

q = Q.get()


def all_gaps_inputs(evidence=()):
    """Answer every gap item with an absent value and select every gap."""
    a = Q.AnswerSet()
    for item_id, rule in G.rules().items.items():
        item = q.items[item_id]
        if item.is_table:
            spec = rule["rows"]
            a.rows[item_id] = {r.key: Q.Answer("answered", {spec["column"]: spec["absent_values"][0]},
                                               respondent_id="u1", reported_at=WHEN)
                               for r in item.table.rows}
        elif "absent_values" in rule:
            a.answers[item_id] = Q.Answer("answered", rule["absent_values"][0],
                                          respondent_id="u1", reported_at=WHEN)
        elif "none_option" in rule:
            a.answers[item_id] = Q.Answer("answered", [rule["none_option"]])
        elif "absent_only_values" in rule:
            a.answers[item_id] = Q.Answer("answered", [rule["absent_only_values"][0]])
        else:
            a.answers[item_id] = Q.Answer("answered", [])
    gaps = G.compute_gaps(q, G.rules(), a, list(evidence))
    for g in gaps:
        if g.needs_decision:
            g.selected = True
    return P.Inputs("TL", "Testland (fictional)", "new", a, list(evidence), gaps, {})


def test_library_rules():
    lib = R.library()
    assert lib.phases == (1, 2, 3, 5)
    for a in lib.actions.values():
        assert a.kpi_ids and a.owner_type
        if a.order_or_notification_may_be_required:
            assert a.relevant_authority_type
    raw = yaml.safe_load((R.CONTENT / "kpis.yaml").read_text(encoding="utf-8"))
    assert all("target" not in k for k in raw["kpis"])


def test_only_selected_gaps_and_phases_respect_dependencies():
    inp = all_gaps_inputs()
    rm = R.build(inp)
    assert len(rm.actions) > 25
    ph = {a.action_id: a.phase for a in rm.actions}
    for a in rm.actions:
        assert a.phase in (1, 2, 3, 5)
        for d in a.depends_on:
            assert ph[d] <= a.phase
        for k in a.kpis:
            assert k.target is None
        assert T.check(" ".join([a.title, a.owner_type, a.relevant_authority_type or ""])) == []
    # deselect G2.3: its action disappears and becomes an outside dependency for others
    for g in inp.gaps:
        if g.code == "G2.3":
            g.selected = False
    rm = R.build(inp)
    ids = {a.action_id for a in rm.actions}
    assert "A-SDI-02" not in ids and "G2.3" in rm.not_selected
    sdi3 = next(a for a in rm.actions if a.action_id == "A-SDI-03")
    assert sdi3.dependencies_outside_roadmap == ["A-SDI-02"] and sdi3.depends_on == []


def test_dependency_pushes_phase(tmp_path):
    raw = yaml.safe_load((R.CONTENT / "actions.yaml").read_text(encoding="utf-8"))
    by = {a["id"]: a for a in raw["actions"]}
    by["A-SDI-02"]["phase"] = 5
    p = tmp_path / "actions.yaml"
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    lib = R.load(p, R.CONTENT / "kpis.yaml")
    rm = R.build(all_gaps_inputs(), lib)
    ph = {a.action_id: a.phase for a in rm.actions}
    assert ph["A-SDI-02"] == 5 and ph["A-SDI-03"] == 5  # default 3, pushed after its dependency
    by["A-SDI-02"]["depends_on"] = ["A-SDI-03"]
    p.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ValueError, match="cycle"):
        R.load(p, R.CONTENT / "kpis.yaml")


def test_owner_and_baseline_from_evidence_only():
    inp, a = scenario()
    a.answers["1.1"] = Q.Answer("answered", "Formally designated agency or cell exists",
                                "Testland Geospatial Cell (fictional)", respondent_id="u1",
                                reported_at=WHEN)
    a.answers["1.2"] = Q.Answer("answered", ["Policy formulation"])
    inp.gaps = G.compute_gaps(q, G.rules(), a, [])
    for g in inp.gaps:
        if g.needs_decision:
            g.selected = True
    act = next(x for x in R.build(inp).actions if x.action_id == "A-INST-02")
    assert act.owner_type == "State geospatial nodal agency or cell"  # self-declared: type only
    assert not act.owner_named_in_evidence
    k = act.kpis[0]
    assert k.baseline_text is None and "self-declared" in k.baseline_note and k.target is None
    evs = [ev("1.1", "documented_unverified", 5, title="Testland Order (fictional)",
              date=date(2026, 1, 9)),
           ev("1.2", "verified", 6, title="Testland Order (fictional)", url="https://example.org/o")]
    inp.evidence = evs
    act = next(x for x in R.build(inp).actions if x.action_id == "A-INST-02")
    assert act.owner_type == "Testland Geospatial Cell (fictional)" and act.owner_named_in_evidence
    k = act.kpis[0]
    assert k.baseline_text.startswith("“Policy formulation” (source: Testland Order")
    assert k.baseline_evidence_id == 6 and k.target is None


def test_order_flag_without_order_text():
    rm = R.build(all_gaps_inputs())
    flagged = [a for a in rm.actions if a.order_or_notification_may_be_required]
    assert {"A-INST-01", "A-INST-03"} <= {a.action_id for a in flagged}
    for a in flagged:
        assert a.relevant_authority_type


def test_build_roadmap_service(people):  # noqa: F811
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered", "No agency or cell exists")
    assert R.build_roadmap(people["view"], aid).actions == []  # nothing selected yet
    G.select_gap(people["rep"], aid, "G1.1", "", True)
    rm = R.build_roadmap(people["view"], aid)
    assert [a.action_id for a in rm.actions] == ["A-INST-01"]
    assert rm.label == "DRAFT FOR REVIEW"
