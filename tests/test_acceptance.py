"""Part 5 acceptance scenario (scripts/acceptance_local.py), run in its own process on a
throw-away database with fictional Testland users; the AI steps use a fake client."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_acceptance_scenario_passes(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SUPABASE", "GROQ", "LLM_"))}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "acceptance_local.py"),
                        str(tmp_path)], cwd=ROOT, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=900)
    results = json.loads((tmp_path / "acceptance_results.json").read_text(encoding="utf-8"))
    failed = [f"{x['step']}. {x['title']}: {x.get('error')}" for x in results
              if x["result"] != "PASS"]
    assert len(results) == 11 and not failed and r.returncode == 0, "\n".join(failed)
