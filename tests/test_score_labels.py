"""Owner decisions at the WS-M checkpoint: claimed-score label, per-dimension evidenced
scores, and confirmation records without personal names."""
import io
import json
import re
import zipfile
from pathlib import Path

from openpyxl import load_workbook

from services import deliverables as D
from services import scoring as S
from services import workflow as W
from services.scoring import DimensionScore
from tests.test_deliverables import AT, ready  # noqa: F401
from tests.test_questionnaire_v2 import people  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
LABEL = "Claimed score — based on reported answers, not yet evidenced"


def _dim(status, evidenced=55.0):
    return DimensionScore(1, "T", 60.0, evidenced, 0.9, 0.7, status, 5, 5)


def test_label_text_is_exact():
    assert LABEL == S.CLAIMED_LABEL


def test_evidenced_score_only_for_dimensions_that_pass():
    assert _dim("published").evidenced_shown == 55.0
    for status in ("provisional", "insufficient"):
        d = _dim(status)
        assert d.evidenced_shown is None
        assert S.evidenced_text(d.evidenced_shown) == "insufficient evidence"


def test_report_labels_every_claimed_score(ready):  # noqa: F811
    aid, _ = ready
    pkg = W.live_package(aid)
    text = D.assessment_report(pkg).text()
    hits = [ln for ln in text.splitlines() if re.search(r"claimed", ln, re.IGNORECASE)]
    assert hits and all(LABEL in ln for ln in hits), hits
    # no dimension passes in this fixture: no evidenced number, no composite, no tier
    for d in pkg.scores.dimensions.values():
        if not d.passes_thresholds:
            assert d.evidenced_shown is None
    assert pkg.scores.evidenced_composite_shown is None
    assert "Evidenced composite (0–100) | insufficient evidence" in text


def test_package_json_scores_and_no_user_ids(ready):  # noqa: F811
    aid, p = ready
    W.confirm(p["rep"], aid, W.CONFIRM_TEXT, True)
    pf = D.generate(p["ana"], aid, "confirmed", AT)
    raw = pf.files["package.json"].decode("utf-8")
    pj = json.loads(raw)
    sc = pj["outputs"]["scores"]
    assert sc["claimed_score_label"] == LABEL
    for d in sc["dimensions"].values():
        assert (d["evidenced"] is None) == (d["evidenced_status"] == "insufficient evidence")
        if d["status"] != "published":
            assert d["evidenced"] is None
    assert sc["composite"]["evidenced"] is None and sc["composite"]["tier"] is None
    for key in ("respondent_id", "confirmed_by", "resolved_by"):
        assert f'"{key}"' not in raw
    for uid in ("rep", "rep2", "rev", "ana"):
        assert f'"{uid}"' not in raw


def test_revision_history_has_role_and_department_not_name(ready):  # noqa: F811
    aid, p = ready
    W.confirm(p["rep"], aid, W.CONFIRM_TEXT, True)
    v = W.versions(p["rep"], aid)[0]
    assert re.fullmatch(r"Confirmed by State representative, Testland Dept, on \d{1,2} "
                        r"[A-Z][a-z]+ \d{4}", v.confirmation_text), v.confirmation_text
    pf = D.generate(p["ana"], aid, "confirmed", AT)
    ws = load_workbook(io.BytesIO(pf.files["TL_6_Evidence_and_Consultation_Annex.xlsx"]))[
        "Revision history"]
    header = [c.value for c in ws[3]]
    row = next(ws.iter_rows(min_row=4, values_only=True))
    assert row[header.index("confirmation")] == v.confirmation_text
    body = b"".join(zipfile.ZipFile(io.BytesIO(pf.zip_bytes)).read(n)
                    for n in pf.files if n.endswith((".md", ".json", ".txt")))
    assert b"Person rep" not in body      # fixture full names never reach the deliverables


def test_app_and_services_use_the_label():
    """Any user-facing string mentioning a claimed score must carry the label."""
    offenders = []
    for path in [*ROOT.glob("pages_modules/*.py"), *ROOT.glob("ui/*.py"),
                 ROOT / "services" / "deliverables.py", ROOT / "services" / "workflow.py"]:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for lit in re.findall(r"[\"“]([^\"”]*(?<![._])\b[Cc]laimed\b[^\"”]*)[\"”]", line):
                if "CLAIMED_LABEL" not in line and "based on reported answers" not in line \
                        and lit not in ("claimed", "claimed_score_label"):
                    offenders.append(f"{path.name}:{n}: {lit}")
    assert not offenders, offenders
