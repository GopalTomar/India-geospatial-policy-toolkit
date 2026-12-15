"""WS-J: clause library, policy builder and text guards."""
from datetime import date, datetime

import pytest

from core import clauses as C
from core import questionnaire as Q
from services import gaps as G
from services import policy_builder as P
from services import textguards as T
from tests.test_questionnaire_v2 import people  # noqa: F401

q = Q.get()
WHEN = datetime(2026, 12, 15, 10, 0)


def scenario(**over):
    a = Q.AnswerSet()

    def put(i, v, text=None, state="answered"):
        a.answers[i] = Q.Answer(state, v, text, respondent_id="u1", reported_at=WHEN)
    put("1.1", "An existing department informally performs nodal functions",
        over.get("agency", "Testland Remote Sensing Centre (fictional)"))
    put("1.6", "Informal or ad hoc")
    put("2.3", "Yes, statewide", "Testland standards list (fictional)")
    put("5.4", "None identified")
    evs = over.get("evidence", [])
    gaps = G.compute_gaps(q, G.rules(), a, evs)
    for g in gaps:
        if g.needs_decision:
            g.selected = over.get("select", {}).get(g.code, True)
    return P.Inputs("TL", "Testland (fictional)", over.get("mode", "new"), a, evs, gaps,
                    {"u1": "Testland Planning Department (fictional)"}), a


def ev(item, status, id_, **kw):
    base = {"id": id_, "item_id": item, "row_key": "", "evidence_type": "Government Order",
            "title": None, "issuer": None, "date": None, "page_clause": None, "url": None,
            "sha256": None, "effective_status": status, "excerpt": None}
    return base | kw


def para(draft, clause_id, kind="provision"):
    return [p for p in draft.paragraphs() if p.clause_id == clause_id and p.kind == kind]


def test_library_shape_and_links():
    lib = C.library()
    assert [s.number for s in lib.sections] == list(range(1, 16))
    assert lib.sections[4].title == "Institutional framework"
    for rule in G.rules().items.values():
        for cid in rule["clauses"]:
            assert rule["code"] in lib.clauses[cid].gaps
    for c in lib.clauses.values():
        if c.gaps:
            assert c.optional and c.objective and c.action_ids


def test_text_guards():
    assert T.operative_phrases("It is hereby  ORDERED that") == ["it is hereby ordered",
                                                                 "hereby ordered"]
    assert T.operative_phrases("In exercise of the powers conferred by section 3")
    assert T.operative_phrases("see G.O. No. 12") and T.operative_phrases("Government Order No. 4")
    assert T.check(T.FINAL_LABEL) == [] and T.check(T.DRAFT_LABEL) == []
    assert T.forbidden_labels("This approved policy") == ["approved policy"]
    assert T.forbidden_labels("final policy, signed off")
    with pytest.raises(T.GuardError):
        T.require_clean("It is hereby ordered")
    # every template in the library is clean (checked at load) and so is a full draft
    for c in C.library().clauses.values():
        for v in c.variants:
            for t in v.text:
                assert T.check(t) == []


def test_clause_loader_rejects_order_text(tmp_path):
    import shutil
    for f in C.CLAUSE_DIR.glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    p = tmp_path / "05_institutional.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace(
        "The State Government will designate", "It is hereby ordered that the State will designate"),
        encoding="utf-8")
    with pytest.raises(T.GuardError):
        C.load(tmp_path)


def test_self_declared_attribution_and_null_placeholder():
    inp, _ = scenario()
    d = P.build(inp)
    assert d.label == "DRAFT FOR REVIEW"
    f = para(d, "INST-01", "finding")[0].text
    assert "as reported by Testland Planning Department (fictional) on 15 December 2026 " \
           "(not yet documented)" in f
    prov = para(d, "INST-01")[0].text
    assert "Testland Remote Sensing Centre (fictional) (as reported by" in prov
    assert "not yet documented" in prov
    # blank name: placeholder, never generic text
    inp, _ = scenario(agency="")
    d = P.build(inp)
    prov = para(d, "INST-01")[0]
    assert "[DATA REQUIRED: 1.1 agency – " in prov.text and prov.placeholders
    assert "Remote Sensing Centre" not in prov.text
    req = [r for r in d.data_requests if r.item_id == "1.1"]
    assert req and req[0].reason == "Detail required for the policy: agency"


def test_documented_and_verified_rendering():
    evs = [ev("1.6", "documented_unverified", 1, title="Testland note (fictional)",
              date=date(2026, 5, 2)),
           ev("2.3", "verified", 2, title="Testland Standards Order (fictional)",
              issuer="Testland IT Department (fictional)", date=date(2026, 3, 1),
              page_clause="para 2", url="https://example.org/tl-standards")]
    inp, _ = scenario(evidence=evs)
    d = P.build(inp)
    f = para(d, "INST-03", "finding")[0].text
    assert "according to Testland note (fictional), dated 2 May 2026" in f
    p = para(d, "SDI-02S")[0]
    assert "according to" not in p.text and "as reported" not in p.text
    note = next(x for x in d.footnotes if x.ref == "2")
    assert note.id in p.footnote_ids and note.kind == "evidence"
    assert note.text == ("Testland Standards Order (fictional), Testland IT Department "
                         "(fictional), 1 March 2026, para 2. https://example.org/tl-standards")
    srcs = [x for x in d.footnotes if x.kind == "source"]
    assert any(x.ref == "NGP2022" and "checked 8 December 2026" in x.text for x in srcs)


def test_selection_drives_inclusion():
    inp, _ = scenario(select={"G1.1": False})
    d = P.build(inp)
    assert not para(d, "INST-01") and not para(d, "INST-01", "finding")
    assert para(d, "INST-03")
    objectives = [p.text for p in d.paragraphs() if p.kind == "objective"]
    assert not any("designate a State geospatial nodal agency" in o for o in objectives)
    assert any(o.startswith("(a) establish a formal interdepartmental") for o in objectives)
    # awaiting decision: excluded and listed as outstanding
    inp, _ = scenario()
    for g in inp.gaps:
        if g.code == "G1.6":
            g.selected = None
    d = P.build(inp)
    assert not para(d, "INST-03") and "Gap G1.6: awaiting the State's decision" in d.outstanding


def test_unknown_and_disputed():
    inp, a = scenario()
    a.answers["2.7"] = Q.Answer("do_not_know")
    a.answers["1.6"] = Q.Answer("disputed")
    inp.gaps = G.compute_gaps(q, G.rules(), a, [])
    for g in inp.gaps:
        if g.needs_decision:
            g.selected = True
    d = P.build(inp)
    ph = para(d, "DGOV-03", "placeholder")[0]
    assert ph.text.startswith("[DATA REQUIRED: 2.7") and "once question 2.7 is answered" in ph.text
    assert not para(d, "INST-04")  # 1.7 is not asked while its trigger 1.6 is disputed
    res = para(d, "INST-03", "placeholder")[0].text
    assert res.startswith("[RESOLUTION REQUIRED: question 1.6")
    assert "Question 1.6: dispute to resolve" in d.outstanding


def test_deterministic_numbering_mode_and_no_amounts():
    inp, _ = scenario()
    d1, d2 = P.build(inp), P.build(inp)
    assert d1.full_text() == d2.full_text()
    assert [s.number for s in d1.sections] == list(range(1, 16))
    assert all(p.number.startswith(f"{s.number}.") for s in d1.sections for p in s.paragraphs)
    assert all(s.paragraphs for s in d1.sections)
    text = d1.full_text()
    for word in ("₹", "Rs.", "crore", "lakh", "INR"):
        assert word not in text
    assert T.check(text) == []
    inp, a = scenario(mode="revision")
    a.answers["1.4"] = Q.Answer("answered", "Adopted but not implemented",
                                "Testland Geospatial Policy (fictional), 2024")
    d = P.build(inp)
    assert "draft revision of the geospatial policy of Testland (fictional)" in \
        para(d, "PRE-01")[0].text
    assert "Testland Geospatial Policy (fictional), 2024" in para(d, "PRE-01")[0].text
    # every provision links back to its questions or is a library-wide clause
    for p in d.paragraphs():
        if p.kind in ("finding", "placeholder"):
            assert p.item_ids


def test_build_policy_service(people):  # noqa: F811
    from services import assessments as A
    from services.authz import PermissionDenied
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered", "No agency or cell exists")
    G.select_gap(people["rep"], aid, "G1.1", "", True)
    for who in ("rep", "ana", "rev", "view"):
        d = P.build_policy(people[who], aid)
        assert para(d, "INST-01") and d.state_name == "Testland (fictional)"
    with pytest.raises(PermissionDenied):
        P.build_policy(people["adm"], aid)
    # finding cites the respondent's organisation from onboarding
    f = para(P.build_policy(people["rep"], aid), "INST-01", "finding")[0].text
    assert "as reported by Testland Dept on " in f
