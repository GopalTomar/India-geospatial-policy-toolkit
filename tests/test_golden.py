"""Golden package for Testland (fictional): the six deliverables of the reproducible sample
scenario (scripts/sample_testland.py) must not change unnoticed.

To accept an intended change: set UPDATE_GOLDEN=1, run this test, review the diff of
tests/golden/testland_final.txt and tests/golden/testland_preview.txt, and commit it."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.golden_text import folder_text

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "golden"


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    out = tmp_path_factory.mktemp("testland")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SUPABASE", "GROQ"))}
    env.update(PYTHONIOENCODING="utf-8", APP_ENV="local")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "sample_testland.py"), str(out)],
                   cwd=ROOT, env=env, check=True, capture_output=True, timeout=600)
    return out


@pytest.mark.parametrize("which", ["final", "preview"])
def test_golden_testland_package(sample, which):
    got = folder_text(sample / which)
    path = GOLDEN / f"testland_{which}.txt"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        path.write_text(got, encoding="utf-8", newline="\n")
    expected = path.read_text(encoding="utf-8")
    if got != expected:
        import difflib
        diff = "".join(list(difflib.unified_diff(expected.splitlines(True), got.splitlines(True),
                                                 "golden", "now", n=1))[:60])
        pytest.fail(f"Testland {which} package changed (UPDATE_GOLDEN=1 to accept):\n{diff}")


def test_golden_has_the_expected_shape(sample):
    final = (GOLDEN / "testland_final.txt").read_text(encoding="utf-8")
    assert final.count("===== TL_") == 13                # the 6 deliverables in 13 files
    assert "FINAL DRAFT — not an approved policy" in final
    assert "approved policy" not in final.replace("not an approved policy", "")
    assert "@" not in final                              # no e-mail addresses
    preview = (GOLDEN / "testland_preview.txt").read_text(encoding="utf-8")
    assert "DRAFT FOR REVIEW" in preview and "FINAL DRAFT" not in preview
