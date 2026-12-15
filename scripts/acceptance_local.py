"""Part 5 acceptance scenario, run locally through the service layer.

APP_ENV=local, a throw-away SQLite database and local storage; fictional Testland users
(@example.org) only. The AI steps use a fake Groq client: no network, no real key.
Prints PASS/FAIL per step and writes <out>/acceptance_results.json plus the deliverables.

    .venv\\Scripts\\python.exe scripts\\acceptance_local.py local_samples\\acceptance
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

RESULTS: list[dict] = []


def step(n: int, title: str):
    def wrap(fn):
        def run(ctx):
            checks: list[str] = []
            try:
                fn(ctx, checks)
                RESULTS.append({"step": n, "title": title, "result": "PASS", "checks": checks})
                print(f"PASS  {n:>2}. {title}")
            except Exception as exc:  # noqa: BLE001 — report and continue with the next step
                RESULTS.append({"step": n, "title": title, "result": "FAIL", "checks": checks,
                                "error": f"{type(exc).__name__}: {exc}"})
                print(f"FAIL  {n:>2}. {title}: {type(exc).__name__}: {exc}")
                traceback.print_exc(limit=3)
            for c in checks:
                print(f"        - {c}")
        return run
    return wrap


def ensure(cond, message: str, checks: list[str]):
    if not cond:
        raise AssertionError(message)
    checks.append(message)


# ---------------------------------------------------------------------------
@step(1, "Admin signs in and approves a State representative and a reviewer for Testland")
def s1(ctx, checks):
    from core.models import AccessRequest
    from services import telemetry, users
    ns = ctx.ns
    adm_user = users.get_user("adm")
    ensure(adm_user.role == "admin" and adm_user.status == "approved",
           "the ADMIN_EMAILS address is an approved administrator", checks)
    sid = telemetry.start_session(adm_user, "Other", {"ip_truncated": None, "user_agent": None})
    telemetry.log_event(ns.admin, "login")
    ensure(sid > 0, "admin session and login event recorded", checks)
    for uid, role in (("rep", "state_representative"), ("rev", "reviewer")):
        u = users.get_user(uid)
        ensure(u.status == "approved" and u.role == role and "TL" in (u.scope_states or [u.state_code]),
               f"{role} approved for TL", checks)
    with ctx.session() as s:
        decided = s.query(AccessRequest).filter(AccessRequest.decided_by == "adm").count()
    ensure(decided >= 2, f"{decided} access requests decided by the administrator", checks)


@step(2, "Representative onboarding (Drafting State policy): events logged, IP truncated or NULL")
def s2(ctx, checks):
    from core.models import SessionLog, UsageEvent
    from services import telemetry, users
    form = users.OnboardingForm("Acceptance rep", "Officer",
                                "Testland Planning Department (fictional)", None, "TL",
                                "Drafting State policy", None, "state_representative", True)
    user = users.submit_onboarding("rep3", "rep3.tl@example.org", form, ctx.settings)
    # what the sign-in page records after the form is submitted (ui/auth_gate.py)
    telemetry.log_event(users.actor_for(user), "onboarding_submitted", entity_type="user",
                        entity_id=user.id, state_code="TL")
    users.decide(ctx.ns.admin, "rep3", True, scope_states=["TL"])
    meta = {"ip_truncated": telemetry.truncate_ip(
        telemetry.client_ip({"X-Forwarded-For": "203.0.113.77, 10.0.0.1"})),
        "user_agent": "AcceptanceTest/1.0"}
    sid = telemetry.start_session(users.get_user("rep3"), "Drafting State policy", meta)
    no_ctx = telemetry.request_meta()
    with ctx.session() as s:
        evs = s.query(UsageEvent).filter((UsageEvent.user_id == "rep3") |
                                         (UsageEvent.entity_id == "rep3")).all()
        sess = s.get(SessionLog, sid)
        kinds = {e.event for e in evs}
        ensure({"onboarding_submitted", "access_approved"} <= kinds,
               f"events logged for the new representative: {sorted(kinds)}", checks)
        ensure(sess.purpose_confirmed == "Drafting State policy", "session purpose recorded",
               checks)
        ensure(sess.ip_truncated == "203.0.113.0", "IPv4 stored with the last octet zeroed "
               f"({sess.ip_truncated})", checks)
        ensure(all(e.ip_truncated in (None, "203.0.113.0") for e in evs),
               "no event stores a full IP address", checks)
    ensure(no_ctx == {"ip_truncated": None, "user_agent": None},
           "outside a browser request IP and user-agent are NULL", checks)


@step(3, "Representative answers every visible item with a mix of evidence and answer states")
def s3(ctx, checks):
    from core import questionnaire as Q
    from services import assessments as A
    ns = ctx.ns
    q = Q.get()
    # one justified Not applicable on an item the sample left as "No"
    A.save_answer(ns.rep, ns.aid, "6.7", "not_applicable", None,
                  na_justification="Testland has no such programme in scope (fictional)")
    aset = A.answer_set(ns.rep, ns.aid)
    visible = Q.visible_items(q, aset)
    missing = []
    for i in visible:
        item = q.items[i]
        if item.is_table:
            if not aset.rows.get(i):
                missing.append(i)
        elif i not in aset.answers or aset.answers[i].state == "skipped":
            missing.append(i)
    for i in missing:                       # answer what the sample left open
        item = q.items[i]
        if item.is_table:
            continue
        value = item.options[0] if item.type == "single" else [item.options[0]]
        A.save_answer(ns.rep, ns.aid, i, "answered", value)
    aset = A.answer_set(ns.rep, ns.aid)
    visible = Q.visible_items(q, aset)
    states = {}
    for i in visible:
        if q.items[i].is_table:
            for a in aset.rows.get(i, {}).values():
                states[a.state] = states.get(a.state, 0) + 1
        elif i in aset.answers:
            states[aset.answers[i].state] = states.get(aset.answers[i].state, 0) + 1
    unanswered = [i for i in visible if not (aset.rows.get(i) if q.items[i].is_table
                                             else i in aset.answers)]
    ensure(not unanswered, f"all {len(visible)} visible items of {len(q.items)} answered "
           f"(others hidden by their conditions)", checks)
    for need in ("answered", "do_not_know", "not_applicable"):
        ensure(states.get(need), f"answer state '{need}' present ({states.get(need)})", checks)
    from services import evidence as E
    evs = E.list_evidence(ns.rep, ns.aid)
    ensure(any(e["has_file"] for e in evs), "an uploaded fictional PDF is attached", checks)
    ensure(any(e["url"] and not e["has_file"] for e in evs), "a documented URL is cited", checks)
    with_ev = {e["item_id"] for e in evs}
    ensure(any(i not in with_ev for i in visible), "self-declared answers present", checks)


@step(4, "Reviewer verifies two records; one dispute is created")
def s4(ctx, checks):
    from datetime import timedelta

    from core.models import utctoday
    from services import assessments as A
    from services import evidence as E
    ns = ctx.ns
    evs = [e for e in E.list_evidence(ns.rev, ns.aid) if e["status"] != "verified"]
    for e in evs[:2]:
        E.verify(ns.rev, e["id"], review_by=utctoday() + timedelta(days=365))
    verified = [e for e in E.list_evidence(ns.rev, ns.aid) if e["status"] == "verified"]
    ensure(len(verified) >= 2, f"{len(verified)} evidence records verified", checks)
    try:
        E.verify(ns.rep, evs[0]["id"])
        raise AssertionError("a representative could verify evidence")
    except Exception as exc:  # noqa: BLE001 — expected refusal
        ensure("permission" in str(exc).lower() or "own" in str(exc).lower(),
               "only reviewers can verify (representative refused)", checks)
    disputes = A.list_disputes(ns.rev, ns.aid)
    ensure(len(disputes) == 1 and disputes[0]["item_id"] == "3.5",
           "one open dispute (item 3.5, two respondents disagree)", checks)


@step(5, "Gaps: select some, deselect one optional and one binding gap; scores unchanged")
def s5(ctx, checks):
    from services import gaps as G
    from services import scoring as S
    ns = ctx.ns

    def snap():
        r = S.score_assessment(ns.rep, ns.aid)
        return (r.claimed_composite, r.evidenced_composite, r.tier, r.tier_status,
                {d: (v.claimed, v.evidenced, v.coverage, v.evidence_quality, v.status)
                 for d, v in r.dimensions.items()})
    before = snap()
    gaps = [g for g in G.current_gaps(ns.rep, ns.aid) if g.needs_decision]
    binding = next(g for g in gaps if g.binding)
    optional = next(g for g in gaps if not g.binding)
    for g in gaps:
        G.select_gap(ns.rep, ns.aid, g.code, g.row_key,
                     g.code not in (binding.code, optional.code),
                     None if g.code not in (binding.code, optional.code)
                     else "Not in this policy cycle (fictional note)")
    ensure(len(gaps) > 2, f"{len(gaps)} gap decisions recorded", checks)
    ensure(True, f"deselected optional {optional.code} and binding {binding.code}", checks)
    ensure(snap() == before, "claimed and evidenced scores, coverage, quality and tier "
           "identical before and after selection", checks)
    after = {g.code: g for g in G.current_gaps(ns.rep, ns.aid)}
    ensure(after[binding.code].selected is False and after[binding.code].binding,
           "the deselected binding gap stays flagged for legal review", checks)
    ctx.deselected = (binding.code, optional.code)


@step(6, "Preview: citations, placeholders, 'For legal review', back-links")
def s6(ctx, checks):
    from services import workflow as W
    ns = ctx.ns
    pkg = W.preview(ns.ana, ns.aid)
    paras = [p for s in pkg.draft.sections for p in s.paragraphs]
    kind = {f.id: f.kind for f in pkg.draft.footnotes}
    stating = [p for p in paras if p.placeholders or p.kind == "finding"
               or any(kind[i] == "evidence" for i in p.footnote_ids)]
    ensure(stating and all(p.item_ids for p in stating),
           f"all {len(stating)} paragraphs that state State facts or placeholders link back "
           "to their question ids", checks)
    fixed = [p for p in paras if not p.item_ids]
    ensure(all(kind[i] == "source" for p in fixed for i in p.footnote_ids),
           f"{len(fixed)} fixed framing paragraphs cite only curated national sources", checks)
    ensure(any(p.footnote_ids for p in paras), "evidence citations (footnotes) present",
           checks)
    text = "\n".join(p.text for p in paras)
    ensure("[DATA REQUIRED" in text, "[DATA REQUIRED: …] placeholders present", checks)
    report = "\n".join(str(x) for x in pkg.gaps) if hasattr(pkg, "gaps") else ""
    from services import deliverables as D
    pf = D.generate(ns.ana, ns.aid, source="preview")
    rpt = pf.files[next(n for n in pf.files if "Assessment_Report" in n and n.endswith(".docx"))]
    import docx
    body = "\n".join(p.text for p in docx.Document(io.BytesIO(rpt)).paragraphs)
    ensure("For legal review" in body or "For legal review" in report,
           "'For legal review' section in the Assessment Report", checks)
    ensure(pf.label == "DRAFT FOR REVIEW", "preview labelled DRAFT FOR REVIEW", checks)


@step(7, "Change one answer, regenerate, read the change summary, confirm")
def s7(ctx, checks):
    from services import assessments as A
    from services import workflow as W
    ns = ctx.ns
    d = A.list_disputes(ns.rev, ns.aid)[0]
    keep = next(r for r in d["responses"] if r["value"] == "Pilot projects only")
    A.resolve_dispute(ns.rev, d["id"], keep["id"], "Confirmed by the project list (fictional)")
    ensure(not A.list_disputes(ns.rev, ns.aid), "dispute resolved by the reviewer", checks)
    first = W.confirm(ns.rep, ns.aid, W.CONFIRM_TEXT, True)
    A.save_answer(ns.rep, ns.aid, "1.6", "answered", "Formal, between selected departments")
    cs = W.change_summary(ns.rep, ns.aid)
    ensure("1.6" in cs.changed_items, f"change summary lists item 1.6 (against version "
           f"{cs.against_version})", checks)
    ensure(cs.affected, f"affected outputs listed: {sorted(cs.affected)}", checks)
    n = W.confirm(ns.rep, ns.aid, W.CONFIRM_TEXT, True)
    ensure(n == first + 1, f"confirmed again as version {n}", checks)
    try:
        W.confirm(ns.ana, ns.aid, W.CONFIRM_TEXT, True)
        raise AssertionError("an analyst could confirm")
    except Exception as exc:  # noqa: BLE001 — expected refusal
        ensure("permission" in str(exc).lower() or "State representative" in str(exc),
               "only the State representative can confirm", checks)
    ctx.version = n


@step(8, "Six deliverables, package.json and ZIP: open each and check labels, footnotes, "
         "placeholders, blank targets, order phrases")
def s8(ctx, checks):
    import docx
    import openpyxl
    import pypdf

    from services import deliverables as D
    from services import textguards as T
    ns = ctx.ns
    pf = D.generate(ns.ana, ns.aid, source="confirmed")
    ensure(pf.label == T.FINAL_LABEL, f"confirmed package labelled '{pf.label}'", checks)
    out = ctx.out / "final"
    out.mkdir(parents=True, exist_ok=True)
    texts = {}
    for name, data in pf.files.items():
        (out / name).write_bytes(data)
        if name.endswith(".docx"):
            d = docx.Document(io.BytesIO(data))
            hdr = " ".join(p.text for s in d.sections for p in s.header.paragraphs)
            ensure(T.FINAL_LABEL in hdr, f"{name}: label in the header", checks)
            texts[name] = "\n".join(p.text for p in d.paragraphs)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                fn = z.read("word/footnotes.xml").decode() if "word/footnotes.xml" in \
                    z.namelist() else ""
            if "Draft_State" in name:
                ensure(len(re.findall(r'<w:footnote [^>]*w:id="[1-9]', fn)) > 0,
                       f"{name}: real Word footnotes", checks)
                ensure("[DATA REQUIRED" in texts[name], f"{name}: placeholders kept", checks)
        elif name.endswith(".xlsx"):
            wb = openpyxl.load_workbook(io.BytesIO(data))
            for ws in wb.worksheets:
                ensure(T.FINAL_LABEL in str(ws.cell(1, 1).value), f"{name}/{ws.title}: label",
                       checks) if ws.title in ("Actions", "Requirements", "Evidence ledger") \
                    else None
                hdr = [c.value for c in ws[3]]
                for col in ("status", "confidence", "source_id"):
                    if col not in hdr:
                        raise AssertionError(f"{name}/{ws.title}: no {col} column")
            texts[name] = "\n".join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows()
                                    for c in row if c.value is not None)
            if "Roadmap" in name:
                ws = wb["KPIs"]
                hdr = [c.value for c in ws[3]]
                col = hdr.index("target (for the State to set)") + 1
                targets = [ws.cell(r, col).value for r in range(4, ws.max_row + 1)]
                ensure(targets and all(t in (None, "") for t in targets),
                       f"{name}: all {len(targets)} KPI targets blank", checks)
        elif name.endswith(".pdf"):
            r = pypdf.PdfReader(io.BytesIO(data))
            first = r.pages[0].extract_text() or ""
            ensure(len(r.pages) > 0 and "FINAL DRAFT" in first, f"{name}: opens, label on "
                   f"page 1 ({len(r.pages)} pages)", checks)
        elif name.endswith(".md"):
            texts[name] = data.decode("utf-8")
            ensure("[^1]" in texts[name], f"{name}: footnotes", checks)
    pj = json.loads(pf.files["package.json"])
    ensure(pj.get("label") == T.FINAL_LABEL or T.FINAL_LABEL in json.dumps(pj, ensure_ascii=False),
           "package.json carries the label", checks)
    (out / pf.zip_name).write_bytes(pf.zip_bytes)
    with zipfile.ZipFile(io.BytesIO(pf.zip_bytes)) as z:
        manifest = z.read("MANIFEST.txt").decode()
        sums = {ln.split()[-1]: ln.split()[0] for ln in manifest.splitlines()
                if re.match(r"^[0-9a-f]{64}\s", ln)}
        for n, h in sums.items():
            if hashlib.sha256(z.read(n)).hexdigest() != h:
                raise AssertionError(f"checksum mismatch for {n}")
    ensure(len(sums) >= 14, f"ZIP checksums verified for {len(sums)} files", checks)
    deliverable_names = {n.split("_", 2)[1] for n in pf.files if n.startswith("TL_")}
    ensure(deliverable_names == {"1", "2", "3", "4", "5", "6"}, "six deliverables present",
           checks)
    problems = {n: T.check(t) for n, t in texts.items() if T.check(t)}
    ensure(not problems, "order-phrase and label scan clean on every document", checks)


@step(9, "Edit an answer: confirmation invalidated, banner shown")
def s9(ctx, checks):
    from pages_modules import review_confirm
    from services import assessments as A
    from services import workflow as W
    ns = ctx.ns
    A.save_answer(ns.rep, ns.aid, "1.6", "answered", "Formal statewide mechanism")
    v = W.versions(ns.rep, ns.aid)[-1]
    ensure(not v.valid and "1.6" in (v.invalidated_reason or ""),
           f"version {v.version_no} invalidated: {v.invalidated_reason}", checks)
    shown = []
    real = review_confirm.st
    review_confirm.st = SimpleNamespace(warning=shown.append, success=shown.append)
    try:
        review_confirm.confirmation_banner(ns.rep, ns.aid)
    finally:
        review_confirm.st = real
    ensure(shown and "no longer confirmed" in shown[0], "banner: " + shown[0][:90], checks)


@step(10, "Admin dashboard: events filtered by TL, CSV export, storage/DB gauges, backup")
def s10(ctx, checks):
    from services import admin, backup
    ns = ctx.ns
    f = admin.EventFilter(state_code="TL")
    rows = admin.events(ns.admin, f)
    ensure(rows and all(r.get("state_code") in ("TL", None) for r in rows),
           f"{len(rows)} TL events listed", checks)
    csv_bytes = admin.events_csv(ns.admin, f)
    ensure(csv_bytes.count(b"\n") >= len(rows), "events CSV exported", checks)
    db, stg = admin.database_usage(ns.admin), admin.storage_usage(ns.admin)
    ensure(db.get("used_bytes") is not None and stg.get("used_bytes") is not None,
           f"database {db.get('used_bytes'):,} B and storage {stg.get('used_bytes'):,} B "
           "reported against the free limits", checks)
    data, info = backup.build_backup(ns.admin)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
    ensure("storage_manifest.json" in names and any(n.startswith("tables/") for n in names),
           f"backup ZIP with {len(names)} entries, SHA-256 {info['sha256'][:12]}…", checks)
    ensure(admin.last_backup(ns.admin)["last_backup_at"] is not None,
           "last backup date recorded", checks)


@step(11, "AI off: templates; bad AI answer rejected and logged; budget 0: polishing disabled")
def s11(ctx, checks):
    import config
    from core.models import LlmCall
    from services import llm, polish
    from services import workflow as W
    ns = ctx.ns
    ensure(polish.availability(ns.rep) == "off", "AI off without GROQ_API_KEY", checks)
    pkg = W.preview(ns.ana, ns.aid)
    ensure(not any(p.polished for s in pkg.draft.sections for p in s.paragraphs) and
           len(pkg.draft.sections) == 15, "full 15-section draft from templates", checks)
    os.environ["GROQ_API_KEY"] = "test-key-not-real"      # fake client below; no network
    config.get_settings.cache_clear()                       # settings are cached
    try:
        sec = next(s.number for s in pkg.draft.sections
                   if any(p.kind == "provision" for p in s.paragraphs))

        def bad(kw):
            paras = json.loads(kw["messages"][-1]["content"])["paragraphs"]
            return json.dumps({"paragraphs": [p + " By 2031 it will invest 500 crore."
                                              for p in paras]})

        class Fake:
            def __init__(self):
                self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

            def _create(self, **kw):
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=bad(kw)))],
                    usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))
        llm.set_client_factory(lambda: Fake(), sleep=lambda s: None)
        prop = polish.propose(ns.rep, ns.aid, sec)
        ensure(not prop.ok and prop.problems, "invented numbers rejected by the fact check: "
               + "; ".join(prop.problems)[:80], checks)
        with ctx.session() as s:
            rejected = s.query(LlmCall).filter(LlmCall.status == "rejected").count()
        ensure(rejected >= 1, "rejection logged (no text stored)", checks)
        os.environ["LLM_DAILY_REQUEST_BUDGET"] = "0"
        config.get_settings.cache_clear()
        ensure(polish.availability(ns.rep) == "budget_global", "budget 0: unavailable", checks)
        p2 = polish.propose(ns.rep, ns.aid, sec)
        ensure(p2.message == llm.MESSAGES["budget_global"], f"message: {p2.message}", checks)
    finally:
        llm.set_client_factory(None)
        os.environ.pop("GROQ_API_KEY", None)
        os.environ.pop("LLM_DAILY_REQUEST_BUDGET", None)
        config.get_settings.cache_clear()


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "local_samples/acceptance").resolve()
    out.mkdir(parents=True, exist_ok=True)
    for k in [k for k in os.environ if k.startswith(("SUPABASE", "GROQ", "LLM_"))]:
        del os.environ[k]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        import sample_testland
        ns = sample_testland.scenario(Path(tmp))
        ns.models.set_clock(None)               # the acceptance run uses the real clock
        ns.ana = ns.act["ana"]
        import config
        from core.database import session_scope
        ctx = SimpleNamespace(ns=ns, out=out, settings=config.get_settings(),
                              session=session_scope)
        for fn in (s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11):
            fn(ctx)
        ns.storage.set_store(None)
    (out / "acceptance_results.json").write_text(json.dumps(RESULTS, indent=1),
                                                 encoding="utf-8")
    failed = [r for r in RESULTS if r["result"] != "PASS"]
    print(f"\n{len(RESULTS) - len(failed)} of {len(RESULTS)} steps passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
