"""WS-M: the six deliverables, package.json, MANIFEST and ZIP."""
import hashlib
import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from docx import Document as DocxDocument
from openpyxl import load_workbook
from pypdf import PdfReader

from core.database import session_scope
from core.models import Export, UsageEvent
from exporters import docx_writer, md_writer, pdf_writer, xlsx_writer
from exporters.model import Document, Para, Sheet, Workbook
from services import assessments as A
from services import deliverables as D
from services import evidence as E
from services import gaps as G
from services import textguards as T
from services import workflow as W
from services.authz import PermissionDenied
from tests.test_questionnaire_v2 import people  # noqa: F401

AT = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def ready(people):  # noqa: F811
    aid = A.create_assessment(people["ana"], "TL")
    rep, rev = people["rep"], people["rev"]
    A.save_answer(rep, aid, "1.1", "answered", "No agency or cell exists")
    A.save_answer(rep, aid, "1.9", "answered", ["Financial constraints", "Legal uncertainty"])
    A.save_answer(rep, aid, "2.3", "answered", "Yes, statewide",
                  text="Testland standards list (fictional)")
    ev = E.add_evidence(rep, aid, "2.3", "Official web page", title="Testland standards page "
                        "(fictional)", issuer="Testland IT Department (fictional)",
                        instrument_date=date(2026, 5, 1), url="https://example.org/tl/std",
                        excerpt="All departments shall follow the listed standards.")
    E.verify(rev, ev, review_by=date.today() + timedelta(days=365))
    A.save_answer(rep, aid, "5.6", "do_not_know")
    G.select_gap(rep, aid, "G1.1", "", True)
    return aid, people


def _files(pf):
    return {n: pf.files[n] for n in pf.files}


def test_preview_package_has_six_deliverables_and_draft_label(ready):
    aid, p = ready
    pf = D.generate(p["ana"], aid, "preview", AT)
    assert pf.label == T.DRAFT_LABEL and pf.version_no is None
    names = sorted(pf.files)
    expected = {f"TL_{n}_{t.replace(' ', '_')}.{e}"
                for n, (_, t, exts) in enumerate(D.DELIVERABLES, 1) for e in exts}
    assert expected | {"package.json", "MANIFEST.txt"} == set(names)
    assert len(expected) == 13
    assert "Not confirmed: this is a preview for review." in pf.warnings
    md_text = pf.files["TL_2_Draft_State_Geospatial_Policy.md"].decode("utf-8")
    assert md_text.splitlines()[2] == "**DRAFT FOR REVIEW**"
    for name, data in pf.files.items():
        if name.endswith(".pdf"):
            assert "DRAFT FOR REVIEW" in PdfReader(io.BytesIO(data)).pages[0].extract_text()


def test_confirmed_package_final_label_footnotes_placeholders(ready):
    aid, p = ready
    W.confirm(p["rep"], aid, W.CONFIRM_TEXT, True)
    pf = D.generate(p["view"], aid, "confirmed", AT)
    assert pf.label == T.FINAL_LABEL and pf.version_no == 1 and pf.version_id
    docx_bytes = pf.files["TL_2_Draft_State_Geospatial_Policy.docx"]
    z = zipfile.ZipFile(io.BytesIO(docx_bytes))
    notes = z.read("word/footnotes.xml").decode("utf-8")
    body = z.read("word/document.xml").decode("utf-8")
    refs = body.count("<w:footnoteReference")
    assert refs > 0 and notes.count("<w:footnote ") == refs + 2   # plus two separators
    assert "Testland standards page (fictional)" in notes
    doc = DocxDocument(io.BytesIO(docx_bytes))
    assert doc.paragraphs[1].text == T.FINAL_LABEL
    assert any(s.name == "Heading 1" for s in (p_.style for p_ in doc.paragraphs))
    shaded = [r for p_ in doc.paragraphs for r in p_.runs
              if r.text.startswith("[DATA REQUIRED") and r.font.highlight_color is not None]
    assert shaded, "placeholders must be shaded"
    hdr = doc.sections[0].header.paragraphs[0].text
    assert T.FINAL_LABEL in hdr and D.UNVERIFIED_NOTE in hdr
    md_text = pf.files["TL_2_Draft_State_Geospatial_Policy.md"].decode("utf-8")
    assert "[^1]: " in md_text and "## Annex A. Data Request list" in md_text
    for word in ("approved policy", "Approved"):
        assert word not in md_text.replace(T.FINAL_LABEL, "")


def test_every_xlsx_row_has_status_confidence_source_and_targets_blank(ready):
    aid, p = ready
    pf = D.generate(p["ana"], aid, "preview", AT)
    for name, data in pf.files.items():
        if not name.endswith(".xlsx"):
            continue
        wb = load_workbook(io.BytesIO(data))
        for ws in wb:
            header = [c.value for c in ws[3]]
            assert {"status", "confidence", "source_id"} <= set(header), (name, ws.title)
            for row in ws.iter_rows(min_row=4, values_only=True):
                assert row[header.index("status")], (name, ws.title, row)
    rm = load_workbook(io.BytesIO(pf.files["TL_5_Implementation_Roadmap.xlsx"]))["KPIs"]
    header = [c.value for c in rm[3]]
    col = header.index("target (for the State to set)")
    rows = list(rm.iter_rows(min_row=4, values_only=True))
    assert rows and all(r[col] in (None, "") for r in rows)
    legal = load_workbook(io.BytesIO(pf.files["TL_3_Legal_and_Regulatory_Alignment_Register.xlsx"]))
    assert "not a legal opinion" in legal["Requirements"]["A2"].value
    assert not any("%" in str(c.value) for ws in legal for row in ws.iter_rows() for c in row
                   if c.value and c.row > 3 and ws.title == "Counts by status")


def test_manifest_zip_and_determinism(ready):
    aid, p = ready
    a = D.generate(p["ana"], aid, "preview", AT)
    b = D.generate(p["ana"], aid, "preview", AT)
    assert a.zip_bytes == b.zip_bytes          # byte-identical for the same inputs and time
    z = zipfile.ZipFile(io.BytesIO(a.zip_bytes))
    assert sorted(z.namelist()) == sorted(a.files)
    assert all(i.date_time == (2026, 12, 15, 12, 0, 0) for i in z.infolist())
    manifest = z.read("MANIFEST.txt").decode("utf-8")
    for name, data in a.files.items():
        if name != "MANIFEST.txt":
            assert f"{hashlib.sha256(data).hexdigest()}  {len(data)}  {name}" in manifest
    for key in ("content_hash: " + a.content_hash, "app_version: 2.0.0",
                "questionnaire_version: ", "rubric_version: ", "gap_rules_version: ",
                "clause_library: ", "action_library: ", "generated_at_utc: 2026-12-15T12:00"):
        assert key in manifest
    pj = json.loads(z.read("package.json"))
    assert pj["content_hash"] == a.content_hash and pj["label"] == T.DRAFT_LABEL
    assert all(k["target"] is None for act in pj["outputs"]["roadmap"] for k in act["kpis"])
    assert {"scores", "gaps", "policy", "notes", "roadmap", "register",
            "data_requests"} <= set(pj["outputs"])


def test_gap_selection_never_changes_report_scores(ready):
    aid, p = ready
    before = json.loads(D.generate(p["ana"], aid, "preview", AT).files["package.json"])
    G.select_gap(p["rep"], aid, "G1.1", "", False, "Not now (fictional)")
    after = json.loads(D.generate(p["ana"], aid, "preview", AT).files["package.json"])
    assert before["outputs"]["scores"] == after["outputs"]["scores"]
    g = {x["code"]: x for x in after["outputs"]["gaps"]}["G1.1"]
    assert g["decision"] != {x["code"]: x for x in before["outputs"]["gaps"]}["G1.1"]["decision"]


def test_download_records_hash_only_and_telemetry(ready):
    aid, p = ready
    pf = D.generate(p["ana"], aid, "preview", AT)
    D.record_download(p["ana"], aid, pf, pf.zip_name)
    D.record_download(p["ana"], aid, pf, "TL_5_Implementation_Roadmap.xlsx")
    with session_scope() as s:
        rows = s.query(Export).all()
        assert [r.fmt for r in rows] == ["zip", "xlsx"]
        assert rows[0].sha256 == hashlib.sha256(pf.zip_bytes).hexdigest()
        assert rows[0].label == T.DRAFT_LABEL and rows[0].created_by == p["ana"].user_id
        assert s.query(UsageEvent).filter_by(event="deliverable_exported").count() == 2


def test_confirmed_needs_a_version_and_unknown_source_fails(ready):
    aid, p = ready
    with pytest.raises(W.WorkflowError, match="no valid confirmed"):
        D.generate(p["ana"], aid, "confirmed", AT)
    with pytest.raises(ValueError):
        D.generate(p["ana"], aid, "everything", AT)


def test_cross_state_actor_denied(ready, monkeypatch):
    aid, p = ready
    monkeypatch.setattr(W, "_state", lambda _aid: "XX")
    with pytest.raises(PermissionDenied):
        D.generate(p["rep"], aid, "preview", AT)


def test_text_guard_blocks_operative_wording(ready, monkeypatch):
    aid, p = ready
    real = D.assessment_report

    def bad(pkg):
        doc = real(pkg)
        doc.add(Para("The cell is hereby constituted with immediate effect."))
        return doc
    monkeypatch.setattr(D, "assessment_report", bad)
    with pytest.raises(T.GuardError):
        D.generate(p["ana"], aid, "preview", AT)


def test_writers_basic():
    doc = Document("Sample (fictional)", T.DRAFT_LABEL,
                   [Para("Text with [DATA REQUIRED: 1.1 – dept – source] here → ≥ 2.",
                         number="1.1", footnotes=["A note."])])
    assert b"<w:footnoteReference" in zipfile.ZipFile(
        io.BytesIO(docx_writer.render(doc, AT))).read("word/document.xml")
    text = PdfReader(io.BytesIO(pdf_writer.render(doc, AT))).pages[0].extract_text()
    assert "DATA REQUIRED" in text and "->" in text
    assert pdf_writer.render(doc, AT) == pdf_writer.render(doc, AT)
    assert md_writer.render(doc).decode().count("[^1]") == 2
    with pytest.raises(ValueError, match="status"):
        xlsx_writer.render(Workbook("W", "L", [Sheet("S", ["a"], [[1]])]), AT)


def test_ooxml_bytes_do_not_depend_on_wall_clock():
    import time
    doc = Document("Sample (fictional)", T.DRAFT_LABEL, [Para("x", footnotes=["n"])])
    wb = Workbook("W", "L", [Sheet("S", ["status", "confidence", "source_id"], [["null", None,
                                                                                 None]])])
    first = (docx_writer.render(doc, AT), xlsx_writer.render(wb, AT))
    time.sleep(1.1)
    assert (docx_writer.render(doc, AT), xlsx_writer.render(wb, AT)) == first
    core = zipfile.ZipFile(io.BytesIO(first[1])).read("docProps/core.xml")
    assert core.count(b"2026-12-15T12:00:00Z") == 2
