"""WS-Q: authorisation on every service function, no string-built SQL, secrets kept out of
logs and error screens, pinned dependencies."""
from __future__ import annotations

import ast
import inspect
import io
import logging
import re
from pathlib import Path

import pytest

from core import logsafe
from services import authz

ROOT = Path(__file__).resolve().parents[1]
SERVICES = sorted((ROOT / "services").glob("*.py"))

# Public functions taking `actor` that legitimately do not call authz.require themselves,
# with the reason. Everything else must call require (directly) or delegate to a function
# that does, passing the actor on.
EXEMPT = {
    "authz.allowed": "the permission check itself",
    "authz.require": "the permission check itself",
    "telemetry.log_event": "records who did something; called after the action was authorised",
    "workflow.log_invalidation": "telemetry for an authorised change",
    "workflow.recheck": "runs after an authorised change; only invalidates confirmations",
    "polish.availability": "reports whether AI is available; reads no assessment data",
}


def _public_actor_functions():
    for f in SERVICES:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name, n in funcs.items():
            if not name.startswith("_") and n.args.args and n.args.args[0].arg == "actor":
                yield f.stem, name, n, funcs


def _checks(node, funcs, seen=()) -> bool:
    """True if `node` calls require/list-filtering allowed+raise, or hands `actor` to a
    function in this module (or another service) that does."""
    for c in ast.walk(node):
        if isinstance(c, ast.Raise) and "PermissionDenied" in ast.unparse(c):
            return True
        if not isinstance(c, ast.Call):
            continue
        fn = ast.unparse(c.func)
        if fn.endswith("require"):
            return True
        passes_actor = any(isinstance(a, ast.Name) and a.id == "actor" for a in c.args)
        if not passes_actor:
            continue
        local = fn if fn in funcs else None
        if local and local not in seen and _checks(funcs[local], funcs, (*seen, local)):
            return True
        if "." in fn and not fn.startswith(("telemetry.", "getattr")):
            return True     # delegated to another service module (checked on its own)
    return False


def test_every_public_service_function_checks_authorisation():
    missing = []
    for mod, name, node, funcs in _public_actor_functions():
        if f"{mod}.{name}" in EXEMPT:
            continue
        if not _checks(node, funcs):
            missing.append(f"services/{mod}.py:{name}")
    assert not missing, "No authorisation check in: " + ", ".join(missing)


def test_exemptions_still_exist():
    names = {f"{m}.{n}" for m, n, _, _ in _public_actor_functions()}
    assert set(EXEMPT) <= names


def test_unapproved_and_anonymous_actors_are_refused(people):
    """Runtime check: every scoped read/write refuses None and pending users."""
    from services import assessments as A
    from services import deliverables as D
    from services import evidence as E
    from services import gaps as G
    from services import legal_register as L
    from services import policy_builder as P
    from services import roadmap as R
    from services import scoring as S
    from services import workflow as W
    aid = A.create_assessment(people["ana"], "TL")
    pending = authz.Actor("p", "state_representative", "pending", ("TL",))
    calls = [lambda a: A.list_assessments(a), lambda a: A.get_assessment(a, aid),
             lambda a: A.answer_set(a, aid),
             lambda a: A.save_answer(a, aid, "1.1", "do_not_know", None),
             lambda a: E.list_evidence(a, aid, "1.1"), lambda a: G.current_gaps(a, aid),
             lambda a: L.register(a, aid), lambda a: P.build_policy(a, aid),
             lambda a: R.build_roadmap(a, aid), lambda a: S.score_assessment(a, aid),
             lambda a: W.status(a, aid), lambda a: W.progress(a, aid),
             lambda a: D.generate(a, aid, source="preview")]
    for actor in (None, pending):
        for call in calls:
            with pytest.raises(authz.PermissionDenied):
                call(actor)


def test_other_state_is_refused(people):
    from services import assessments as A
    from services import workflow as W
    aid = A.create_assessment(people["ana"], "TL")
    outsider = authz.Actor("x", "state_representative", "approved", ("XX",))
    for call in (lambda: A.answer_set(outsider, aid), lambda: W.progress(outsider, aid),
                 lambda: A.save_answer(outsider, aid, "1.1", "do_not_know", None)):
        with pytest.raises(authz.PermissionDenied):
            call()


def test_record_download_needs_permission(people):
    from services import assessments as A
    from services import deliverables as D
    aid = A.create_assessment(people["ana"], "TL")
    pf = D.generate(people["rep"], aid, source="preview")
    with pytest.raises(authz.PermissionDenied):
        D.record_download(people["adm"], aid, pf, pf.zip_name)   # admins cannot download
    D.record_download(people["rep"], aid, pf, pf.zip_name)


def test_llm_complete_needs_permission(monkeypatch):
    from services import llm
    viewer = authz.Actor("v", "viewer", "approved", ("TL",))
    with pytest.raises(authz.PermissionDenied):
        llm.complete(viewer, "polish", "s", "u")
    with pytest.raises(authz.PermissionDenied):
        llm.complete(None, "copilot", "s", "u")
    with pytest.raises(authz.PermissionDenied):
        llm.complete(viewer, "anything-else", "s", "u")


def test_no_string_built_sql():
    bad = []
    for f in [*SERVICES, *(ROOT / "core").glob("*.py")]:
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r"(text|exec_driver_sql|execute)\(\s*f[\"']", src):
            bad.append(f"{f.name}:{src[:m.start()].count(chr(10)) + 1}")
        for m in re.finditer(r"(text|execute)\([^)]*(%|\.format\()", src):
            bad.append(f"{f.name}:{src[:m.start()].count(chr(10)) + 1}")
    assert not bad, bad


# --- secrets out of logs ------------------------------------------------------------
# Secret-shaped values are assembled at run time so that no key-like literal is committed.
FAKE_JWT = ".".join(["ey" + "J" + "x" * 16, "ey" + "J" + "y" * 20, "z" * 24])
FAKE_GROQ = "gs" + "k_" + "Fake" * 6
OTHER_GROQ = "gs" + "k_" + "Other" * 5
FAKE_BREVO = "xkey" + "sib-" + "0f" * 10


class _S:
    supabase_anon_key = "anon-key-fake-0123456789"
    supabase_service_role_key = FAKE_JWT
    groq_api_key = FAKE_GROQ
    database_url = "postgresql://postgres.abc:s3cret-Pass-word@pooler.example.org:6543/postgres"


def test_scrub_redacts_values_and_shapes():
    logsafe.install(_S())
    text = (f"key={_S.groq_api_key} jwt={FAKE_JWT} anon={_S.supabase_anon_key} "
            f"url={_S.database_url} other={OTHER_GROQ} brevo={FAKE_BREVO}")
    out = logsafe.scrub(text)
    for secret in (_S.groq_api_key, FAKE_JWT, _S.supabase_anon_key, "s3cret-Pass-word",
                   OTHER_GROQ, FAKE_BREVO):
        assert secret not in out
    assert "postgres.abc:[redacted]@pooler.example.org" in out
    assert logsafe.scrub("an ordinary sentence, 2026") == "an ordinary sentence, 2026"


def test_log_filter_redacts_messages_args_and_tracebacks():
    logsafe.install(_S())
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.addFilter(logsafe.RedactingFilter())
    log = logging.getLogger("test.security")
    log.addHandler(h)
    log.propagate = False
    try:
        log.warning("connecting with %s", _S.database_url)
        try:
            raise RuntimeError(f"bad key {_S.groq_api_key}")
        except RuntimeError:
            log.exception("failed")
    finally:
        log.removeHandler(h)
    out = buf.getvalue()
    assert "s3cret-Pass-word" not in out and _S.groq_api_key not in out
    assert "RuntimeError" in out and "[redacted]" in out


def test_production_errors_are_scrubbed(monkeypatch):
    import app
    shown = []
    monkeypatch.setattr(app.st, "error", lambda msg: shown.append(msg))

    def boom():
        raise RuntimeError(f"database password {_S.database_url}")
    monkeypatch.setitem(app.PAGES, "boom", boom)

    class Prod:
        is_local = False
    app.render_page(Prod(), "boom")
    assert shown and "s3cret" not in shown[0] and "database" not in shown[0]
    assert re.search(r"reference [0-9a-f]{8}", shown[0])

    class Local:
        is_local = True
    with pytest.raises(RuntimeError):
        app.render_page(Local(), "boom")     # local development shows the real error


def test_streamlit_hides_error_details():
    cfg = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert re.search(r'showErrorDetails\s*=\s*"none"', cfg)
    assert re.search(r"maxUploadSize\s*=\s*10\b", cfg)


def test_user_facing_errors_are_our_own_messages():
    """Pages show str(exc) only for the app's own exception types, never arbitrary ones."""
    allowed = {"AuthError", "ValidationError", "AnswerError", "PermissionDenied",
               "EvidenceError", "UploadError", "ValueError", "WorkflowError"}
    for f in [*(ROOT / "pages_modules").glob("*.py"), *(ROOT / "ui").glob("*.py")]:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
            uses_msg = any(isinstance(c, ast.Call) and ast.unparse(c).startswith("str(exc")
                           for c in ast.walk(h))
            if not uses_msg:
                continue
            names = {ast.unparse(e).split(".")[-1] for e in
                     (h.type.elts if isinstance(h.type, ast.Tuple) else [h.type])}
            assert names <= allowed, f"{f.name}: shows message of {names - allowed}"


# --- dependencies ---------------------------------------------------------------------
def test_requirements_are_pinned():
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if not line or line.startswith("-r"):
                continue
            assert re.fullmatch(r"[A-Za-z0-9_.\-]+(\[[a-z,]+\])?==[0-9][0-9A-Za-z.\-]*", line), line


def test_service_role_key_never_reaches_ui_code():
    for f in [ROOT / "app.py", *(ROOT / "pages_modules").glob("*.py"),
              *(ROOT / "ui").glob("*.py")]:
        src = f.read_text(encoding="utf-8")
        assert "service_role_key" not in src, f.name


def test_signature_of_require():
    assert list(inspect.signature(authz.require).parameters)[:3] == ["actor", "action",
                                                                     "state_code"]


def test_workflows_do_not_print_secrets():
    import yaml
    for f in (ROOT / ".github" / "workflows").glob("*.yml"):
        src = f.read_text(encoding="utf-8")
        wf = yaml.safe_load(src)
        assert wf.get("permissions") is not None, f"{f.name}: set least-privilege permissions"
        for line in src.splitlines():
            if "secrets." in line and not line.lstrip().startswith("#"):
                # secrets may only be mapped into env, never interpolated into commands
                assert re.match(r"\s+[A-Z_]+: \$\{\{ secrets\.[A-Z_]+ \}\}\s*$", line), line
        assert "print(url" not in src and "echo $" not in src
        for m in re.finditer(r"uses: ([^@\s]+)@(\S+)", src):
            assert re.fullmatch(r"[0-9a-f]{40}", m.group(2)), f"pin {m.group(1)} to a commit"
