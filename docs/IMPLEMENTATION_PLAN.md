# Implementation Plan — State Geospatial Policy Toolkit v2 (branch `feature/v2-evidence-auth`)

> On approval this file is copied verbatim to `docs/IMPLEMENTATION_PLAN.md`, and `docs/PROGRESS.md` is created
> (baseline: **20 passed** on `main` code, Python 3.12.10, venv). Commits: author "Gopal Tomar" + GitHub
> no-reply e-mail (set in local git config), **no Claude co-author lines or "Generated with" footers**, in
> commits or the PR body.

## Context
v1 is a session-state Streamlit app: 24 self-rated questions, 5 legal booleans, an 11-section generic drafter,
SQLite on local disk, and a user-pasted Groq key. Takshashila's Geospatial Programme needs v2: State/UT
representatives answer the 50-item questionnaire v4 with evidence, and the tool produces **six deliverables**
in which every statement is traceable to evidence or visibly marked missing. It must run on free tiers only
(Supabase + Brevo + Groq + Streamlit Community Cloud + GitHub Actions), behind Supabase email-OTP auth with
admin approval, role/State scoping and usage tracking. Precedence: confirmed decisions (9 Dec) → questionnaire
v4 → design doc → existing code; plus the brief's overrides (6 deliverables, no order text, FINAL DRAFT, gap
selection separate and never changes scores).

Spec files: `docs/BUILD_BRIEF.md`, `docs/specs/policy_toolkit_questions.md` (committed);
`docs/specs/confirmed_decisions.md`, `docs/specs/design_document.md` (local, git-ignored, followed).
`docs/METHODOLOGY.md` (WS-S) becomes the public explanation, marked "pending Geospatial Programme review".

## Target architecture (layers)
```
app.py ── ui/ (shell, nav, chips, components; Streamlit only)
         pages_modules/  (thin: call services, render)
services/  (all business logic; every public fn takes `actor` first → services/authz.require())
core/      config-free infrastructure: database.py (SQLAlchemy engine/session), models.py, storage.py,
           auth.py (Supabase OTP client), content.py (YAML loaders), rag.py, pdf_ingest.py, data_loader.py
content/   questionnaire_v2.yaml, rubric_v1.yaml, gap_rules.yaml, sources.yaml, requirements.yaml,
           clauses/*.yaml (15), actions.yaml, kpis.yaml
exporters/ docx (real footnotes), pdf, md, xlsx, package (json + zip + MANIFEST)
migrations/ Alembic (0001 schema, 0002 RLS — postgres only)
```
Same SQLAlchemy models on SQLite (local/tests) and Supabase Postgres (production, pooler URI,
`pool_pre_ping=True`, `pool_size=2`, `max_overflow=2`). No DDL at page load.

## Library versions (verified available; pin in requirements.txt / requirements-dev.txt)
streamlit 1.68.0 (has `st.context.headers`, `st.context.ip_address`), supabase 2.34.1, groq 1.7.0,
SQLAlchemy 2.1.10, alembic 1.20.1, psycopg[binary] 3.3.10, PyYAML 6.0.5, python-docx 1.2.0 (has
`iter_inner_content`; **no footnote API** → small OPC helper adds `footnotes.xml`), openpyxl 3.1.5,
reportlab 5.1.3, filetype 1.2.0 (MIME by content); dev: pytest, pytest-cov 7.1.0, ruff 0.17.7,
bandit 1.9.4, pip-audit 2.10.1. Each SDK signature (`sign_in_with_otp`, `verify_otp`, storage
`create_signed_url`, groq `chat.completions.create` reasoning params) is checked with `inspect` in its WS
before use.

## Workstreams (in order; each: implement → `pytest -q` → commit when green → update PROGRESS.md)

**WS-A Config & self-check** — rewrite `config.py`: `get(key)` reads `st.secrets` then env; typed `Settings`
with all brief keys + defaults (`GROQ_MODEL=openai/gpt-oss-120b`, budgets 80/10/8, retention 365, upload 10 MB,
idle 60). Remove llama defaults, `ALLOW_SERVER_API_KEY` and the user-pasted-key panel (`core/toolkit.ai_settings_panel`).
`self_check(settings)` → list of errors in production: missing required secret; `DATABASE_URL` is sqlite;
`DEV_AUTH_BYPASS` set; anon key whose JWT `role` claim is `service_role` or equals the service key; app renders
an error screen + `st.stop()`. Local: SQLite `data/app.db`, `storage/` folder, optional bypass with red banner.
Add `.env.example`, `.streamlit/secrets.toml.example` (keys, no values); extend `.gitignore` (`uploads/`,
`storage/`, `backups/`, `.coverage`, `htmlcov/`, `coverage.xml`). Tests: self-check matrix.

**WS-B Persistence** — `core/models.py` (SQLAlchemy 2 typed), `core/database.py`, Alembic `migrations/`.
Tables per brief: users, access_requests, sessions_log, usage_events, assessments, assessment_versions,
assignments, responses, evidence, disputes, sources, requirements, alignment, gaps, gap_selections, clause_uses,
actions, kpis, data_requests, consultation_comments, exports, audit_log, llm_calls, llm_cache, backups_log
(+ `otp_requests` for email throttling — recorded as assumption). UTC timestamps, FKs, indexes, small JSON
columns, no blobs. `audit_log` append-only (service has insert only; Postgres trigger blocks UPDATE/DELETE).
Migration 0002 (postgres only): `ENABLE ROW LEVEL SECURITY` on every table, no policies. Test: models create on
SQLite; RLS test runs only with `TEST_DATABASE_URL`. `scripts/migrate.py` wraps `alembic upgrade head`;
admin page offers "Run migrations". Old `core/db.py` replaced; State-attribute overrides kept as a table.

**WS-C Auth & authorisation** — `core/auth.py`: Supabase client (anon key, server-side) `send_code(email)`
(throttle 1/60 s, 5/h per email hash) and `verify_code(email, token)`; session tokens only in
`st.session_state`; refresh before expiry; idle sign-out; sidebar logout. Onboarding form → `users`
(pending) + `access_requests` + privacy acceptance (version + timestamp). `ADMIN_EMAILS` auto-approved
as admin. `services/authz.py`: `Actor(user_id, role, status, state_codes)`; single permission table for the
brief's role matrix; `require(actor, action, state_code=None)` raises `PermissionDenied`. Scope: state_rep
= one State; reviewer/viewer/analyst = admin-assigned list of State codes. Tests: one per matrix row +
cross-State denial + pending/suspended denial. Dev bypass picks fictional `*@example.org` users.

**WS-D Usage tracking** — `services/telemetry.py`: `log_event(actor, event, entity_id=None, meta=None)`
(no answer text), client IP from first `X-Forwarded-For` (fallback `st.context.ip_address`) truncated
(IPv4 /24 → last octet 0, IPv6 /48), user-agent, NULL when absent; session purpose confirmation each sign-in.
All brief events wired. `services/admin.py`: filtered queries (date, State, org, role, purpose, event),
aggregates, CSV, approve/suspend, delete/anonymise user, purge > retention, DB size (`pg_database_size`,
SQLite file size locally), storage usage, LLM budget today, last backup. `docs/PRIVACY_NOTICE.md` rendered
in-app, marked "to be reviewed by Takshashila before launch". Tests: IP truncation, NULL, no text stored.

**WS-E Questionnaire engine** — `content/questionnaire_v2.yaml` from `docs/specs/policy_toolkit_questions.md`
(50 items, options in printed order, table schemas, text follow-ups, glossary 35 terms), checked line by line.
"Ask if" as a tiny parser (`item op value`, `any/not`, `and/or`; no `eval`). Answer states answered |
do_not_know | not_applicable (+ justification) | skipped. Evidence panel fields per brief; uploads: size cap,
MIME by content (filetype + allow-list PDF/DOCX/XLSX/CSV/PNG/JPG), SHA-256, `core/storage.py`
(Local / Supabase private bucket, key `assessment/<id>/<sha256>`, signed URLs 120 s, authorised only),
personal-data warning. Autosave, resume, last edited by/at, glossary tooltips + Glossary page.
Test: YAML vs Markdown spec (all items, option order, rules).

**WS-F Evidence verification** — `services/evidence.py`: statuses; reviewer queue; verify (H for Act/Rules/
Gazette/G.O./notification, M for official web page/other) or return with note; reviewer cannot verify own
submission; conflicting answers → `disputes`, never overwrite, excluded from scoring; `review_by` default
+12 months, expired weight 0.

**WS-G Scoring** — `content/rubric_v1.yaml` from the design doc's item mapping (score per option 0–4;
`ordinal|count|highest|table_mean|not_scored`; ranked items + 2.2, 3.2, 6.3 not scored; weights, thresholds
0.70/0.60, tiers 40/70). `services/scoring.py` rewritten: dimension 0–100, coverage, evidence quality
(1/0.75/0.4/0), claimed vs evidenced, composite, tier on evidenced composite only when every dimension
passes thresholds else provisional / insufficient evidence. Retire `READINESS_QUESTIONS`,
`LEGAL_COMPONENTS`, `services/compliance.py`, `classifier`, old tests (CHANGELOG).

**WS-H Gaps** — `content/gap_rules.yaml` (absence values per item, gap code G<item>, severity, implications,
intervention clause/action ids, requirement link → binding flag). `services/gaps.py`: identified /
reported_absence / data_required (+Data Request) / excluded; selections in `gap_selections`; the exact
prompt text; "For legal review" with the exact sentence; selection change → invalidation. Tests: selection
never changes scores; binding flag; DNK → data request.

**WS-I Legal register** — `content/sources.yaml` (Appendix A, 15 rows, `checked_on: 2026-12-08`, binding
class; Best-practice-only items flagged), `content/requirements.yaml` (R01–R12 paraphrased, `clause_ref:
null`, tested_by items). `services/legal_register.py`: engine proposes Aligned / Partially aligned / Not
addressed / Insufficient evidence; reviewer-only Conflicting (both texts) and Not applicable (reason); counts,
unresolved, For legal review; **no percentage**; disclaimer line; staleness warning > 180 days.

**WS-J Clause library & policy builder** — 15 `content/clauses/*.yaml` (enabling, non-operative wording,
typed slots `{name:evidence(1.1)}`, variants establish/formalise/strengthen, aligns_with, optional,
action_ids). `services/policy_builder.py`: render by evidence status (fact+footnote / "According to…" /
"As reported by…" / `[RESOLUTION REQUIRED: …]` / `[DATA REQUIRED: item – department – source]`), each
paragraph carries its item ids; `services/textguards.py` scans for operative-order phrases.

**WS-K Roadmap** — `content/actions.yaml`, `kpis.yaml`; actions only from selected gaps; phases Y1/2/3/5
respecting dependencies; owner types; baselines from evidence or NULL; target always NULL; order flag +
`relevant_authority_type` only.

**WS-L Review workflow** — `services/workflow.py`: stepper state, meters, canonical input hash, dependency
map item→rule→clause→action for change summary, confirm (state_rep of that State, exact checkbox text) →
immutable `assessment_versions` row with `content_hash`; any later input change → `invalidated_at` +
banner. Labels DRAFT FOR REVIEW / FINAL DRAFT — not an approved policy.

**WS-M Six deliverables** — `services/deliverables.py` builds the six from a confirmed (or preview) version;
exporters DOCX (Word heading styles, numbered clauses, real footnotes), PDF, MD, XLSX (status, confidence,
source_id on every row), `package.json`, ZIP + `MANIFEST.txt` (SHA-256 per file, app/rubric/questionnaire
versions, version hash, timestamp). In memory; `exports` stores hash + metadata. Retire pages: readiness,
legal_compliance, policy_generator, roadmap_generator, gap_analysis (old), exporter, workflow, comparison,
citizen_impact, entrepreneurship. Keep/adapt: State context, India map, Best practices, Copilot.

**WS-N LLM** — `services/llm.py` replaces `core/llm.py`: server key only; polish one section on demand;
Copilot RAG answers only from retrieved passages with ids, else exactly "Data not available in the
framework."; `services/factcheck.py` (numbers, dates, URLs, capitalised multi-word names, clause refs,
locked tokens); budgets global/user/RPM, ~6,000-token cap, `llm_cache`, 30 s timeout, 2 retries with
`retry-after`; `llm_calls` without text; UI message "AI polishing unavailable today — template text used";
admin sees remaining budget. Copilot in-app uploader removed (Cloud disk not persistent).

**WS-O Seed data** — keep seed CSVs + NULL discipline; add sources table seed; extend
`tests/test_data_authenticity.py` (every source URL + checked_on; every clause/requirement cites a source id).

**WS-P UI/UX** — sidebar per brief; stepper Assess → Gaps & selection → Preview → Confirm → Downloads;
status chips with text labels (not colour alone), evidence meter per dimension, empty states, `html.escape`
on all user text in `unsafe_allow_html`. Version 2.0.0 in footer.

**WS-Q Security** — authz on every service read/write (tests), parameterised SQLAlchemy only, service key
never rendered/logged (log filter), scrubbed user-facing errors, pinned requirements + requirements-dev,
`ruff`, `bandit -r core services pages_modules exporters` (medium+), `pip-audit` clean.

**WS-R Tests & CI** — all tests listed in the brief, golden Testland package (byte-stable except timestamps
injected), AppTest smoke for pages with dev bypass. `.github/workflows/ci.yml` (ruff, bandit, pip-audit,
pytest `--cov=core --cov=services --cov-fail-under=80`), `keepalive.yml` (cron every 2 days, `SELECT 1`
via `SUPABASE_DB_URL`, prints only "ok"). UI-only helpers live in `ui/`, outside the coverage target.

**WS-S Docs & deploy** — README, USER_GUIDE, ADMIN_GUIDE, DEPLOYMENT (click-by-click Supabase/Brevo/Groq/
Streamlit/GitHub/first admin/weekly backup), PRIVACY_NOTICE, METHODOLOGY (pending review), CHANGELOG;
`__version__ = "2.0.0"`; Dockerfile (python 3.12, migrations at start, Python-based health check — slim
image has no curl).

## Owner's additions (approved 15 Dec 2026)
1. **Checkpoints — stop and wait for OK:** after WS-E (show `questionnaire_v2.yaml` vs the questionnaire,
   item by item) and after WS-M (sample Testland deliverables).
2. **Backup pushes:** `git push origin feature/v2-evidence-auth` after every green workstream. Never push to `main`.
3. **Stop and ask** before any step that needs real credentials (Supabase, Brevo, Groq).
4. PROGRESS.md records "State Benchmarking (evidenced scores only)" as a **future feature**, not part of v2.

## Key assumptions (to record in PROGRESS.md)
- Analyst/reviewer/viewer scope = admin-assigned list of State codes; state_rep exactly one.
- "Testland (fictional)" (`TL`) is selectable only when `APP_ENV=local` (tests/acceptance); never in production; seed CSV stays 36 rows.
- Extra table `otp_requests` for email throttling (hashed email).
- International best-practice summaries (UK, Singapore, …) are unsourced: kept only with a visible "summary — source not yet verified" label; the two Indian precedents get their Appendix A URLs. Listed as an open question.
- Rubric ladders, thresholds, clause wording, gap rules: design proposals, labelled "pending Geospatial Programme review".
- Old `data/app.db` v1 assessments are not migrated.

## Verification
- After each WS: `.venv\Scripts\python.exe -m pytest -q`; from WS-Q on also `ruff check .`, `bandit -r core services pages_modules exporters -ll`, `pip-audit -r requirements.txt`.
- Part 5: `scripts/acceptance_local.py` drives the 11 steps through the service layer on SQLite + local storage (APP_ENV=local, bypass for that run only), opens every export with python-docx/openpyxl/pypdf, checks labels, footnotes, placeholders, blank targets, order-phrase scan, ZIP checksums; plus `streamlit run app.py` smoke via AppTest. Supabase re-run of steps 1–3 and 8 only if `.streamlit/secrets.toml` has credentials (otherwise recorded "not run: no credentials").
- Part 6: gitignore check, staged-file scan for keys/real emails before each commit, push, `gh pr create` titled "v2: evidence-backed policy package, Supabase auth, usage tracking" (no Claude footer), no merge/deploy; final message lists PR URL, secrets, go-live steps.
