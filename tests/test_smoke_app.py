"""AppTest smoke run: every page, for every role, with the development sign-in bypass on a
throw-away database (scripts/smoke_app.py, run in its own process)."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_page_renders_for_every_role():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SUPABASE", "GROQ"))}
    env["PYTHONIOENCODING"] = "utf-8"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "smoke_app.py")], cwd=ROOT,
                       env=env, capture_output=True, text=True, encoding="utf-8", timeout=900)
    tail = "\n".join(r.stdout.splitlines()[-20:])
    assert r.returncode == 0 and "smoke: OK" in r.stdout, tail
