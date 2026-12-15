"""WS-P: navigation stepper, role-filtered sidebar, accessible chips, escaping."""
from datetime import UTC, datetime

from services import workflow as W
from tests.test_questionnaire_v2 import people  # noqa: F401
from ui import components as C
from ui import nav


def _pr(asked=10, answered=0, documented=0, awaiting=0, disputes=0, latest=None):
    m = W.Meter(asked, answered, documented, 0)
    return W.Progress(m, {1: m}, awaiting, disputes, latest)


def _v(valid=True):
    return W.VersionInfo(1, 2, "u", datetime(2026, 12, 15, tzinfo=UTC),
                         None if valid else datetime(2026, 12, 16, tzinfo=UTC),
                         None if valid else "Answer changed (1.1)", "h" * 64)


def test_stepper_order_and_pages():
    steps = nav.stepper(_pr())
    assert [s.title for s in steps] == ["Assess", "Gaps and selection", "Preview", "Confirm",
                                        "Downloads"]
    assert [(s.page, s.stage) for s in steps] == [
        ("assessment", None), ("gaps", None), ("workflow", "preview"),
        ("workflow", "confirm"), ("workflow", "download")]


def test_stepper_status_in_words():
    s = nav.stepper(_pr(answered=4, awaiting=2))
    assert s[0].status == "4 of 10 answered" and s[0].kind == "progress"
    assert s[1].status == "2 to decide"
    assert s[3].status == "not confirmed" and s[4].status == "preview only"
    s = nav.stepper(_pr(answered=10, latest=_v(True)))
    assert (s[0].kind, s[3].status, s[4].status) == ("done", "version 2 confirmed", "ready")
    s = nav.stepper(_pr(answered=10, latest=_v(False)))
    assert s[3].status == "confirmation invalidated" and s[3].kind == "warn"
    s = nav.stepper(_pr(answered=3, disputes=1))
    assert s[0].status == "1 disputed"
    for step in nav.stepper(None):
        assert step.status == "choose an assessment"
    # the label carries the status in words and a symbol, not only colour
    assert nav.stepper(_pr(answered=4))[0].label == "◐ 1. Assess — 4 of 10 answered"


def test_sidebar_items_by_role(people):  # noqa: F811
    def pages(who):
        return [p for _, p in nav.reference_items(people[who])]
    assert "review" in pages("rev") and "review" not in pages("rep")
    assert "admin" not in pages("rep")
    for who in ("rep", "rev", "ana", "view"):
        assert {"legal", "registers", "copilot", "state_explorer", "india_map",
                "best_practices", "glossary", "privacy"} <= set(pages(who))


def test_chip_escapes_text_and_has_words():
    h = C.chip_html("<script>x</script>", "warn")
    assert "<script>" not in h and "&lt;script&gt;" in h
    assert 'role="status"' in h and "!" in h


def test_chip_contrast_meets_aa():
    def lum(hexcol):
        rgb = [int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    for _, fg, bg in C.CHIP_STYLES.values():
        a, b = sorted((lum(fg), lum(bg)), reverse=True)
        assert (a + 0.05) / (b + 0.05) >= 4.5, (fg, bg)


def test_meter_text():
    assert C.meter_text(W.Meter(0, 0, 0, 0)) == "No questions apply yet"
    assert C.meter_text(W.Meter(8, 5, 3, 1)) == "5 of 8 answered · 3 with documents (1 verified)"


def test_progress_matches_meter(people):  # noqa: F811
    from services import assessments as A
    aid = A.create_assessment(people["ana"], "TL")
    A.save_answer(people["rep"], aid, "1.1", "answered", "No agency or cell exists")
    pr = W.progress(people["view"], aid)
    assert pr.meter.answered == 1 and sum(m.answered for m in pr.by_dimension.values()) == 1
    assert pr.meter.asked == sum(m.asked for m in pr.by_dimension.values())
