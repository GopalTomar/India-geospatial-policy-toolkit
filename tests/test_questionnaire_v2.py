"""WS-E: questionnaire_v2.yaml matches the questionnaire spec, and the engine works."""
import io
import re
from pathlib import Path

import pytest
import yaml

import config
from core import conditions as C
from core import questionnaire as Q

ROOT = Path(config.BASE_DIR)
SPEC = (ROOT / "docs" / "specs" / "policy_toolkit_questions.md").read_text(encoding="utf-8")
YAML = yaml.safe_load((ROOT / "content" / "questionnaire_v2.yaml").read_text(encoding="utf-8"))
EXPECTED_IDS = [f"{d}.{n}" for d, count in ((1, 9), (2, 8), (3, 8), (4, 8), (5, 9), (6, 8))
                for n in range(1, count + 1)]


# --- independent reading of the Markdown spec ---------------------------------
def spec_blocks() -> dict[str, list[str]]:
    lines = SPEC.split("Glossary of Terms")[0].splitlines()
    blocks, current = {}, None
    for ln in lines:
        m = re.match(r"^(\d\.\d+) (.+)$", ln)
        if m:
            current = m.group(1)
            blocks[current] = [m.group(2)]
        elif current and ln.strip() and not ln.startswith("### "):
            blocks[current].append(ln.strip())
    return blocks


BLOCKS = spec_blocks()
ITEMS = {i["id"]: i for i in YAML["items"]}


def test_all_50_items_present_in_order():
    assert list(BLOCKS) == EXPECTED_IDS
    assert [i["id"] for i in YAML["items"]] == EXPECTED_IDS


@pytest.mark.parametrize("item_id", EXPECTED_IDS)
def test_item_matches_spec(item_id):
    block, item = BLOCKS[item_id], ITEMS[item_id]
    assert item["text"] == block[0]
    assert item["printed_type"] == block[1]
    assert item["dimension"] == int(item_id[0])
    assert ("Ask if:" in block[1]) == bool(item["ask_if_text"]) == bool(item["ask_if"])
    if item["ask_if_text"]:
        assert item["ask_if_text"] in block[1]
    if block[1].startswith("Table"):
        assert item["type"] == "table"
        table_lines = [b for b in block if b.startswith("|")]
        header = [c.strip() for c in table_lines[0].strip("|").split("|")]
        labels = [c["label"] for c in item["table"]["columns"]]
        if item["table"].get("register"):
            assert labels == header
            assert item["table"]["rows"] == []
        else:
            assert [item["table"]["row_header"]] + labels == header
            rows = [ln.strip("|").split("|")[0].strip() for ln in table_lines[2:]]
            assert [r["label"] for r in item["table"]["rows"]] == rows
        option_line = next((b for b in block[2:] if not b.startswith("|")), "")
        for col in item["table"]["columns"]:
            if col["type"] == "single":
                # header followed by options in printed order
                assert f"{col['label']}: " + " • ".join(col["options"]) in option_line
    else:
        assert item["options"] == block[2].split(" • ")
        expected_type = ("ranked" if "ranked" in block[1] or "with priorities" in block[1]
                         else "multiple" if block[1].startswith("Multiple") else "single")
        assert item["type"] == expected_type
    if "(text)" in block[1]:
        assert item["follow_up"] and item["follow_up"]["prompt"]


def test_not_scored_items():
    not_scored = {i for i, it in ITEMS.items() if not it["scored"]}
    assert not_scored == {"1.9", "2.8", "3.8", "4.8", "5.9", "6.8", "2.2", "3.2", "6.3"}


def test_glossary_35_terms_verbatim():
    gl = SPEC.split("Glossary of Terms")[1]
    rows = [ln.strip("|").split("|") for ln in gl.splitlines() if re.match(r"^\| \d+ \|", ln)]
    assert len(rows) == 35 == len(YAML["glossary"])
    for (no, term, definition), g in zip(rows, YAML["glossary"]):
        assert (int(no), term.strip(), definition.strip()) == (g["no"], g["term"],
                                                              g["definition"])
    linked = {t for i in YAML["items"] for t in i["glossary"]}
    assert linked <= {g["term"] for g in YAML["glossary"]}


def test_yaml_regenerates_identically(tmp_path, monkeypatch):
    from scripts import build_questionnaire as b
    monkeypatch.setattr(b, "OUT", tmp_path / "q.yaml")
    b.main()
    assert (tmp_path / "q.yaml").read_text(encoding="utf-8") == \
        (ROOT / "content" / "questionnaire_v2.yaml").read_text(encoding="utf-8")


def test_loader_validates_every_rule_literal():
    q = Q.load()
    assert len(q.items) == 50 and len(q.glossary) == 35
    bad = YAML.copy()
    bad_items = [dict(i) for i in YAML["items"]]
    bad_items[4] = dict(bad_items[4], ask_if='1.4 != "Nope"')
    bad["items"] = bad_items
    p = Path(config.BASE_DIR) / ".pytest_cache" / "bad_q.yaml"
    p.parent.mkdir(exist_ok=True)
    p.write_text(yaml.safe_dump(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="not an option"):
        Q.load(p)


# --- conditions ---------------------------------------------------------------
def test_condition_parser_is_safe():
    for src in ('__import__("os")', '1.1 == "x"; rm', "open(1.1)", '1.1 == x', ""):
        with pytest.raises(C.ConditionError):
            C.parse(src) if src else C.parse(" ")


def test_condition_semantics():
    vals = {"1.1": "B", "2.1": ["X", "Y"]}
    rows = {"2.2": [{"status": "Pilot"}, {"status": "Proposed"}]}
    ev = lambda s: C.evaluate(C.parse(s), lambda i: vals.get(i, C.MISSING),
                              lambda i: rows.get(i, []))
    assert ev('1.1 == "B"') and ev('1.1 in ["A", "B"]') and ev('1.1 not in ["A"]')
    assert ev('2.1 contains "X"') and ev('not 2.1 contains "Z"')
    assert ev('any(2.2.status == "Pilot")') and ev("rows(2.2) > 1") and not ev("rows(2.2) > 2")
    assert not ev('1.9 == "A"') and not ev('1.9 != "A"')  # unanswered → false
    assert ev('(1.1 == "A" or 1.1 == "B") and 2.1 contains any ["Q", "Y"]')


def _aset(**answers):
    a = Q.AnswerSet()
    for k, v in answers.items():
        item_id = k[1:].replace("_", ".")
        a.answers[item_id] = Q.Answer("answered", v)
    return a


@pytest.mark.parametrize("answers,item,shown", [
    ({"i1_1": "No agency or cell exists"}, "1.2", False),
    ({"i1_1": "Proposed or under establishment"}, "1.2", False),
    ({"i1_1": "An existing department informally performs nodal functions"}, "1.3", True),
    ({"i1_1": "Formally designated agency or cell exists"}, "1.2", True),
    ({}, "1.2", False),
    ({"i1_4": "No"}, "1.5", False), ({"i1_4": "Under development"}, "1.5", True),
    ({"i1_6": "None"}, "1.7", False), ({"i1_6": "Informal or ad hoc"}, "1.7", True),
    ({"i2_1": ["None"]}, "2.2", False), ({"i2_1": ["Centralised state GIS portal"]}, "2.2", True),
    ({"i3_1": "None"}, "3.2", False), ({"i3_1": "Under development"}, "3.2", True),
    ({"i4_1": "No trained personnel available"}, "4.2", False),
    ({"i4_1": "Selected departments"}, "4.2", True),
    ({"i4_4": "Regular programmes"}, "4.5", True),
    ({"i4_4": "Pilot or planned programmes"}, "4.5", False),
    ({"i5_1": "None identified"}, "5.2", False), ({"i5_1": "Under development"}, "5.3", True),
    ({"i6_1": "None"}, "6.2", False), ({"i6_1": "Pilot use"}, "6.2", True),
    ({"i6_4": "Pilot services only"}, "6.5", True), ({"i6_4": "Under development"}, "6.5", False),
])
def test_ask_if_rules(answers, item, shown):
    q = Q.get()
    assert (item in Q.visible_items(q, _aset(**answers))) is shown


def test_table_triggered_rules():
    q = Q.get()
    a = _aset(i2_1=["Centralised state GIS portal"], i6_1="Pilot use")
    assert "3.3" not in Q.visible_items(q, a)  # 2.2 empty → hidden
    a.rows["2.2"] = {"r-1": Q.Answer("answered", {"system_name": "A", "status": "Proposed"})}
    v = Q.visible_items(q, a)
    assert "3.3" not in v and "3.4" not in v
    a.rows["2.2"]["r-2"] = Q.Answer("answered", {"system_name": "B", "status": "Pilot"})
    v = Q.visible_items(q, a)
    assert "3.3" in v and "3.4" not in v  # only one Pilot/Operational system
    a.rows["2.2"]["r-3"] = Q.Answer("answered", {"system_name": "C",
                                                 "status": "Operational but currently unavailable"})
    assert "3.4" in Q.visible_items(q, a)
    a.rows["6.2"] = {"agriculture": Q.Answer("answered", {"status": "Pilot"})}
    assert "6.3" not in Q.visible_items(q, a)
    a.rows["6.2"]["land_administration"] = Q.Answer("answered", {"status": "Operational"})
    assert "6.3" in Q.visible_items(q, a)
    # 2.1 = None hides 2.2 and therefore 3.3/3.4 as well
    a.answers["2.1"] = Q.Answer("answered", ["None"])
    v = Q.visible_items(q, a)
    assert "2.2" not in v and "3.3" not in v


def test_do_not_know_on_trigger_hides_dependants():
    q = Q.get()
    a = Q.AnswerSet()
    a.answers["1.4"] = Q.Answer("do_not_know")
    assert "1.5" not in Q.visible_items(q, a)


# --- answer validation -------------------------------------------------------
def test_validation_rules():
    q = Q.get()
    with pytest.raises(Q.AnswerError):
        Q.validate(q.items["1.1"], "answered", "Something else")
    with pytest.raises(Q.AnswerError, match="not offered"):
        Q.validate(q.items["1.1"], "not_applicable", na_justification="x")
    with pytest.raises(Q.AnswerError, match="Explain why"):
        Q.validate(q.items["1.7"], "not_applicable", na_justification=" ")
    assert Q.validate(q.items["1.7"], "do_not_know").value is None
    with pytest.raises(Q.AnswerError, match="Explain your answer"):
        Q.validate(q.items["5.4"], "answered", "Not applicable (explain)")
    with pytest.raises(Q.AnswerError, match="cannot be combined"):
        Q.validate(q.items["2.1"], "answered", ["None", "Centralised state GIS portal"])
    multi = Q.validate(q.items["1.2"], "answered", ["Capacity building", "Policy formulation"])
    assert multi.value == ["Policy formulation", "Capacity building"]  # printed order
    ranked = Q.validate(q.items["2.8"], "answered", ["Funding and technical staff",
                                                     "Metadata catalogue"])
    assert ranked.value == ["Funding and technical staff", "Metadata catalogue"]  # rank kept


def test_table_row_validation():
    q = Q.get()
    row = Q.validate(q.items["2.5"], "answered",
                     {"availability": "Unavailable", "coverage": "Statewide"}, row_key="base_maps")
    assert row.value == {"availability": "Unavailable"}  # hidden column dropped
    with pytest.raises(Q.AnswerError, match="whole number"):
        Q.validate(q.items["4.2"], "answered", {"trained_staff_number": 2.5},
                   row_key="agriculture")
    ok = Q.validate(q.items["4.2"], "answered", {"adequacy": "Insufficient"},
                    row_key="agriculture")
    assert "trained_staff_number" not in ok.value  # blank stays blank, never estimated
    with pytest.raises(Q.AnswerError, match="cannot be changed"):
        Q.validate(q.items["4.2"], "answered", {"row_label": "X", "adequacy": "Sufficient"},
                   row_key="agriculture")
    assert Q.validate(q.items["4.2"], "answered", {"row_label": "Forests",
                                                   "adequacy": "Sufficient"},
                      row_key="other_specify").value["row_label"] == "Forests"
    with pytest.raises(Q.AnswerError, match="Unknown row"):
        Q.validate(q.items["2.5"], "answered", {"availability": "Available"}, row_key="nope")


# --- service layer: assessments, answers, evidence ----------------------------
LOCAL = config.load_settings({"APP_ENV": "local", "ADMIN_EMAILS": "admin@example.org"})


@pytest.fixture
def people(fresh_db, tmp_path):
    from core import storage
    from services import users
    storage.set_store(storage.LocalStorage(tmp_path / "store"))

    def onboard(uid, email, role, state):
        f = users.OnboardingForm("Person " + uid, "Officer", "Testland Dept", None, state,
                                 "Research", None, role, True)
        return users.submit_onboarding(uid, email, f, LOCAL)
    adm = users.actor_for(onboard("adm", "admin@example.org", "analyst", "OTHER"))
    for uid, email, role in (("ana", "analyst@example.org", "analyst"),
                             ("rep", "rep.tl@example.org", "state_representative"),
                             ("rep2", "rep2.tl@example.org", "state_representative"),
                             ("rev", "reviewer.tl@example.org", "reviewer"),
                             ("view", "viewer.tl@example.org", "viewer")):
        onboard(uid, email, role, "TL")
        users.decide(adm, uid, True, scope_states=["TL"])
    get = lambda uid: users.actor_for(users.get_user(uid))
    yield {k: get(k) for k in ("ana", "rep", "rep2", "rev", "view")} | {"adm": adm}
    storage.set_store(None)


def test_assessment_answers_and_scope(people):
    from services import assessments as A
    from services.authz import PermissionDenied
    with pytest.raises(PermissionDenied):
        A.create_assessment(people["rep"], "TL")
    aid = A.create_assessment(people["ana"], "TL", "Testland (fictional) assessment")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "Formally designated agency or cell exists",
                  text="Testland Geospatial Cell (fictional), Order TL-1")
    A.save_answer(rep, aid, "1.2", "answered", ["Policy formulation"])
    with pytest.raises(Q.AnswerError, match="not asked"):
        A.save_answer(rep, aid, "1.5", "answered", "No funding")
    with pytest.raises(PermissionDenied):
        A.save_answer(people["view"], aid, "1.4", "answered", "No")
    with pytest.raises(PermissionDenied):
        A.save_answer(people["rev"], aid, "1.4", "answered", "No")
    key = A.new_register_row_key()
    A.save_answer(rep, aid, "2.1", "answered", ["Centralised state GIS portal"])
    A.save_answer(rep, aid, "2.2", "answered", {"system_name": "Testland GIS (fictional)",
                                                "status": "Pilot"}, row_key=key)
    aset = A.answer_set(people["view"], aid)
    assert aset.answers["1.1"].value.startswith("Formally")
    assert aset.rows["2.2"][key].value["status"] == "Pilot"
    A.remove_register_row(rep, aid, "2.2", key)
    assert not A.answer_set(rep, aid).rows.get("2.2")
    edited = A.last_edited(rep, aid)
    assert edited["1.1"].by_name == "Person rep" and edited[""].at is not None
    prog = A.progress(rep, aid)
    assert prog[1]["answered"] == 2 and prog[1]["visible"] == 7  # 1.5/1.7 wait for 1.4/1.6


def test_conflicting_respondents_marked_disputed(people):
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.6", "answered", "Informal or ad hoc")
    A.save_answer(people["rep2"], aid, "1.6", "answered", "None")
    aset = A.answer_set(people["rep"], aid)
    assert aset.answers["1.6"].state == "disputed"
    assert "1.7" not in Q.visible_items(Q.get(), aset)


def test_cross_state_read_denied(people):
    from services import assessments as A
    from services import users
    from services.authz import PermissionDenied
    aid = A.create_assessment(people["ana"], "TL")
    f = users.OnboardingForm("Kerala Person", "Officer", "Dept", None, "KL", "Research", None,
                             "state_representative", True)
    import services.states as st
    code = [c for c, _ in st.available_states(LOCAL) if c != "TL"][0]
    f.state_code = code
    users.submit_onboarding("other", "other@example.org", f, LOCAL)
    users.decide(people["adm"], "other", True)
    other = users.actor_for(users.get_user("other"))
    with pytest.raises(PermissionDenied):
        A.get_assessment(other, aid)
    assert A.list_assessments(other) == []
    assert [a["id"] for a in A.list_assessments(people["view"])] == [aid]


def _pdf():
    return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _docx():
    import docx
    d = docx.Document()
    d.add_paragraph("Testland (fictional) order")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_upload_checks():
    from core import storage
    assert storage.check_upload(_pdf(), "x.bin", 1).kind == "PDF"
    assert storage.check_upload(_docx(), "x.docx", 1).kind == "DOCX"
    assert storage.check_upload(b"a,b\n1,2\n", "t.csv", 1).kind == "CSV"
    for data, name in ((b"MZ\x90\x00" + b"\x00" * 100, "evil.pdf"), (b"a,b\n", "t.txt"),
                       (b"", "e.pdf")):
        with pytest.raises(storage.UploadError):
            storage.check_upload(data, name, 1)
    with pytest.raises(storage.UploadError, match="larger"):
        storage.check_upload(_pdf() + b"0" * (1024 * 1024), "big.pdf", 1)
    sha = "a" * 64
    assert storage.object_key(7, sha) == f"assessment/7/{sha}"
    with pytest.raises(ValueError):
        storage.object_key(7, "../../etc")


def test_evidence_capture_and_download(people):
    from services import assessments as A
    from services import evidence as E
    from services.authz import PermissionDenied
    aid = A.create_assessment(people["ana"], "TL")
    rep = people["rep"]
    A.save_answer(rep, aid, "1.1", "answered", "Formally designated agency or cell exists")
    with pytest.raises(E.EvidenceError, match="web address"):
        E.add_evidence(rep, aid, "1.1", "Government Order", title="G.O. TL-1 (fictional)")
    with pytest.raises(E.EvidenceError, match="too long"):
        E.add_evidence(rep, aid, "1.1", "Self-declared", excerpt="x" * 301)
    with pytest.raises(E.EvidenceError, match="http"):
        E.add_evidence(rep, aid, "1.1", "Official web page", url="javascript:alert(1)")
    sd = E.add_evidence(rep, aid, "1.1", "Self-declared")
    eid = E.add_evidence(rep, aid, "1.1", "Government Order", title="G.O. TL-1 (fictional)",
                         issuer="Testland IT Department (fictional)",
                         excerpt="The Testland Geospatial Cell is constituted.",
                         upload=(_pdf(), "order.pdf"), settings=LOCAL)
    with pytest.raises(PermissionDenied):
        E.add_evidence(people["view"], aid, "1.1", "Self-declared")
    rows = {r["id"]: r for r in E.list_evidence(people["rev"], aid, "1.1")}
    assert rows[sd]["status"] == "self_declared" and rows[sd]["confidence"] == "L"
    assert rows[eid]["status"] == "documented_unverified" and rows[eid]["confidence"] == "M"
    assert rows[eid]["has_file"] and len(rows[eid]["sha256"]) == 64
    assert (rows[eid]["review_by"] - rows[eid]["submitted_at"].date()).days in (364, 365, 366)
    f = E.open_file(people["rev"], eid, LOCAL)
    assert f["data"] == _pdf() and f["name"].endswith(".pdf")


@pytest.mark.parametrize("statuses,shown", [
    (["Proposed", "Under development", "Pilot"], False),
    (["Proposed", "Under development", "Proposed"], False),
    (["Pilot", "Operational statewide"], True),
    (["Operational for selected departments", "Operational but currently unavailable"], True),
    (["Operational statewide", "Under development"], False),
])
def test_3_4_counts_only_pilot_or_operational_platforms(statuses, shown):
    q = Q.get()
    a = _aset(i2_1=["Department-specific GIS portals"])
    a.rows["2.2"] = {f"r-{n}": Q.Answer("answered", {"system_name": f"S{n}", "status": st})
                     for n, st in enumerate(statuses)}
    assert ("3.4" in Q.visible_items(q, a)) is shown


def test_do_not_know_trigger_lists_pending_follow_ons():
    q = Q.get()
    a = Q.AnswerSet()
    a.answers["1.4"] = Q.Answer("do_not_know")
    a.answers["2.1"] = Q.Answer("do_not_know")
    a.answers["1.6"] = Q.Answer("answered", "None")  # real answer: 1.7 simply not asked
    pend = {p.item_id: p for p in Q.pending_follow_ons(q, a)}
    assert pend["1.5"].note == "to be asked once 1.4 is answered"
    assert pend["2.2"].trigger_id == "2.1"
    assert pend["3.3"].note == "to be asked once 2.2 is answered"  # chained
    assert pend["3.4"].trigger_id == "2.2"
    assert "1.7" not in pend and "1.2" not in pend  # unanswered triggers are not listed
    for item_id in pend:
        assert item_id not in Q.visible_items(q, a)
    a.answers["1.4"] = Q.Answer("answered", "Under development")
    assert "1.5" not in {p.item_id for p in Q.pending_follow_ons(q, a)}
    t = Q.AnswerSet()
    t.answers["6.1"] = Q.Answer("answered", "Pilot use")
    t.rows["6.2"] = {"agriculture": Q.Answer("do_not_know")}
    assert {p.item_id for p in Q.pending_follow_ons(q, t)} == {"6.3"}
