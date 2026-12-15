# BUILD BRIEF — State Geospatial Policy Toolkit v2
## Evidence-backed, authenticated, free-tier production build (Supabase + Streamlit Community Cloud + Groq)

Repository: https://github.com/GopalTomar/India-geospatial-policy-toolkit (branch `main`, public)
Local clone: `C:\Users\gopal\India-geospatial-policy-toolkit` (Windows, PowerShell, VS Code)
First admin: the email(s) the owner puts in the `ADMIN_EMAILS` secret (never hard-code an address).
Limits below were checked on 14–15 Dec 2026; re-check them on the providers' own pages before launch.

---

## PART 0 — How you must work

You are the lead engineer upgrading the **State Geospatial Policy Toolkit** (Python, Streamlit) for the
Takshashila Institution's Geospatial Programme. Representatives of Indian States/UTs will use it to
produce a **draft State Geospatial Policy** and five supporting deliverables, with every statement
traceable to evidence. Trust is the product: one invented fact, number, name, date, URL or legal status
is a release-blocking defect.

1. **Read before you write.** Read every file in the repo and every spec in `docs/specs/`. Then use plan
   mode, write `docs/IMPLEMENTATION_PLAN.md`, show it, and **wait for approval** before coding.
2. **Progress log.** Keep `docs/PROGRESS.md` (workstreams, status, decisions, assumptions, open questions)
   updated after every workstream so a new session can resume.
3. **Small, tested steps.** One workstream at a time; run `pytest -q` after each; commit after each green
   workstream. Never leave the branch failing.
4. **Never fabricate** — in code, seed data, tests, fixtures, docs or UI copy. Unknown = `None`, shown as
   "Data not available". Test fixtures use only **"Testland (fictional)"**, code `TL`, and example
   addresses on the reserved domain `example.org`.
5. **Verify library APIs** (Streamlit, supabase-py, groq, SQLAlchemy, Alembic, python-docx, openpyxl,
   reportlab) against the installed versions before use. Never guess signatures.
6. **Secrets and personal data:** never print, log or commit them. The repo is **public** — treat every
   committed byte as public. No real email addresses in code, tests or docs. `.env`,
   `.streamlit/secrets.toml`, `*.db`, `uploads/`, `storage/`, `backups/` stay git-ignored.
7. **Zero cost rule.** Use only free tiers. Do not add any service, dependency, add-on or setting that
   needs a payment method or a paid plan. If a requirement seems to need one, stop and ask.
8. **Ask only when blocked** (e.g. missing credentials). Otherwise choose the most reasonable option,
   record it under "Assumptions" in `docs/PROGRESS.md`, and continue.
9. **British/Indian English** in UI copy and documents.
10. **Windows:** give PowerShell commands (`.venv\Scripts\Activate.ps1`), use `pathlib`, no POSIX-only scripts.

---

## PART 1 — Setup

### 1.1 Starting state
The repo is already cloned and open. Run `git status` first: there may be uncommitted local changes
(e.g. in `docs/`). Show them and ask whether to keep and commit them before branching. Then:
```powershell
git checkout -b feature/v2-evidence-auth
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -q     # record the baseline result in docs/PROGRESS.md
```

### 1.2 Specifications (in `docs/specs/`)
1. `geospatial_toolkit_confirmed_decisions_2.docx` — confirmed functional requirements, 9 Dec 2026
2. `policy_toolkit_questions_updated_4.docx` — questionnaire (6 dimensions, 50 items, "Ask if" rules, glossary)
3. `State_Geospatial_Policy_Toolkit_Evidence-Backed_Policy_Package_Design_2.docx` — design document
If 1 or 2 is missing, stop and ask. Convert each to Markdown (`pandoc` if installed, else `python-docx`)
into `docs/specs/*.md` and commit.

### 1.3 Precedence when specs disagree
1. Confirmed decisions (9 Dec 2026) → 2. Questionnaire v4 → 3. Design document → 4. Existing code.

Overrides you must apply (the design document is superseded on these):
- **Six deliverables**, not 22 artefacts.
- **No Government Orders, notifications, Cabinet notes or any operative order text.** The roadmap may only
  *identify* that an order may be required and the *type of authority* that would consider it.
- **No "signed-off" package.** Use: check-in/preview → edit & regenerate → confirm → generate FINAL DRAFT
  → download editable DOCX. "FINAL DRAFT" is not approved policy.
- **Gap identification and gap selection are separate.** A representative may decline to address a gap;
  it stays in the Assessment Report as "Not selected". Selection never changes scores.

---

## PART 2 — Free-tier stack and the limits you must design for

| Service | Use | Free-tier limits that shape the design |
|---|---|---|
| **Supabase** (Free plan) | PostgreSQL, Storage (evidence files), Auth (email one-time code) | 500 MB database per project; 1 GB file storage; 50 MB max file; 5 GB egress; 2 active projects; **project pauses after 1 week of inactivity**; no automatic backups. Built-in email: only to project team members, ~2 emails/hour — **custom SMTP required for real users** |
| **Brevo** (Free plan) | SMTP for Supabase Auth emails | 300 emails/day; "Sent with Brevo" footer; sender address must be verified |
| **Groq** (Free plan) | `openai/gpt-oss-120b` | Docs page (copy of 14 Dec 2026) lists **10 requests/min, 100 requests/day, 8K tokens/min, 200K tokens/day**. Confirm on the organisation's limits page; make every limit configurable |
| **Streamlit Community Cloud** | Hosting from the public GitHub repo | App sleeps after ~12 h without traffic and wakes on visit; shared resources; local disk not persistent |
| **GitHub Actions** (public repo) | CI and a Supabase keep-alive job | Free for public repositories |

Design consequences (mandatory):
1. **All persistent data in Supabase**, never on Streamlit's disk.
2. **Keep-alive:** a GitHub Actions workflow (`.github/workflows/keepalive.yml`, cron every 2 days) runs a
   trivial read-only query against Supabase using a repository secret, so the project does not pause.
   It must print nothing sensitive.
3. **Storage budget:** default `MAX_UPLOAD_MB=10`; PDF/DOCX/XLSX/CSV/PNG/JPG only; encourage URLs over
   uploads; admin page shows database size (`pg_database_size`) and storage usage against 500 MB / 1 GB
   with warnings at 70% and 90%.
4. **Backups (no paid backups):** admin "Download full backup" button (ZIP of all tables as CSV/JSON + a
   storage manifest with SHA-256). Never written to the repo, GitHub artifacts or any public place. Show a
   "last backup" date and a reminder after 7 days.
5. **LLM budget:** global daily cap `LLM_DAILY_REQUEST_BUDGET` (default **80**, below the 100/day limit),
   per-user daily cap (default 10), per-minute throttle (default 8), requests under ~6,000 tokens,
   results cached by input hash, and full template fallback. The app must be complete with the LLM off.
6. **Email budget:** in-app throttle on login-code requests (per email: 1 per 60 s, 5 per hour).

---

## PART 3 — Non-negotiable principles (enforce in code and tests)

1. **Proof-in-Hand.** Every answer, table cell and register row carries a status: `verified`,
   `documented_unverified`, `self_declared`, `disputed`, `expired`, `null`.
2. **Rendering by status:**
   - verified → fact + footnote (instrument title, issuer, date, clause/page, URL or file hash)
   - documented_unverified → "According to [document], dated [date], …"
   - self_declared → "As reported by [department] on [date] (not yet documented)."
   - disputed → both positions in the Assessment Report; policy shows `[RESOLUTION REQUIRED: …]`
   - null → `[DATA REQUIRED: <item> – <department> – <official source to consult>]` + Data Request row
3. **NULL is never zero.** NULL, "Do not know" and justified "Not applicable" are excluded from
   denominators and reported as "insufficient evidence".
4. **Headcounts and money are never estimated.**
5. **The LLM never introduces facts.** It only polishes wording of an assembled clause; a fact check
   rejects any new number, date, proper noun, URL or legal citation, and any change to locked placeholders.
6. **Deterministic engines:** scoring, gap identification, legal statuses, registers, KPIs — no LLM.
7. **KPI targets are always blank**; baselines only from evidence.
8. **Owners are institution types** unless evidence names the body exactly.
9. **Legal register is an analytical aid, not a legal opinion** — print that line on it.
10. **Labels:** "DRAFT FOR REVIEW" before confirmation; "FINAL DRAFT — not an approved policy" after.
    Never "approved", "final policy" or "signed off".

---

## PART 4 — Workstreams (implement in this order)

### WS-A  Configuration, secrets, startup self-check
- `config.py` reads `st.secrets` then environment. Keys:
  `APP_ENV` (`local|production`), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`
  (server-side only), `DATABASE_URL` (Supabase **connection pooler** URI — check Supabase's connect page
  for the IPv4-compatible pooler string; use SQLAlchemy `pool_pre_ping=True`, small pool),
  `SUPABASE_STORAGE_BUCKET` (private bucket, e.g. `evidence`), `GROQ_API_KEY`,
  `GROQ_MODEL=openai/gpt-oss-120b`, `GROQ_FALLBACK_MODEL` (default empty),
  `LLM_DAILY_REQUEST_BUDGET=80`, `LLM_PER_USER_DAILY=10`, `LLM_RPM=8`, `ADMIN_EMAILS`,
  `PRIVACY_NOTICE_VERSION`, `TELEMETRY_RETENTION_DAYS=365`, `MAX_UPLOAD_MB=10`, `SESSION_IDLE_MINUTES=60`.
- Remove `llama-3.3-70b-versatile` / `llama-3.1-8b-instant` defaults and the user-pasted-key path in production.
- Add `.streamlit/secrets.toml.example` and `.env.example` with every key and **no values**.
- **Startup self-check:** in `production`, show an error screen and stop if any required secret is missing,
  `DATABASE_URL` is SQLite, the service-role key could reach the browser, or `DEV_AUTH_BYPASS` is set.
- Local development: SQLite + local storage folder + optional dev bypass (red banner), only when `APP_ENV=local`.

### WS-B  Persistence: SQLAlchemy 2.x + Alembic on Supabase Postgres
- Replace ad-hoc SQLite code in `core/db.py`. Alembic migrations; `alembic upgrade head` run locally (or by
  an admin-only action) before deploy — never DDL on every page load.
- **Enable Row Level Security on every table with no permissive policies**, so Supabase's public REST API
  exposes nothing; the app connects server-side only. Migration + a test against Postgres when
  `TEST_DATABASE_URL` is set.
- Tables (UTC timestamps, indexes, foreign keys):
  `users`, `access_requests`, `sessions_log`, `usage_events`, `assessments`, `assessment_versions`
  (immutable once confirmed; `content_hash`, `confirmed_by/at`, `invalidated_at/reason`), `assignments`,
  `responses` (`answer_state`: answered | do_not_know | not_applicable | skipped; `na_justification`),
  `evidence` (type, instrument title, issuer, date, url, `file_key`, `file_sha256`, mime, size, page/clause,
  excerpt ≤300 chars, status, confidence H/M/L/NULL, submitted_by, verified_by/at, `review_by`), `disputes`,
  `sources`, `requirements` (`binding` flag, `clause_ref` nullable), `alignment`, `gaps`, `gap_selections`
  (**separate table**), `clause_uses`, `actions` (`order_or_notification_may_be_required`,
  `relevant_authority_type`), `kpis` (target always NULL from engine), `data_requests`,
  `consultation_comments`, `exports`, `audit_log` (append-only), `llm_calls` (no prompt/answer text),
  `llm_cache` (input hash → accepted polished text), `backups_log`.
- Respect the 500 MB budget: no file blobs in Postgres; small JSON columns; telemetry purged after retention.

### WS-C  Authentication and authorisation (Supabase Auth, email one-time code)
- Sign-in with **email + 6-digit one-time code** using supabase-py (`sign_in_with_otp`, then `verify_otp`
  — confirm names in the installed version). Codes avoid redirect problems inside Streamlit and work for
  `gov.in` / `nic.in` addresses.
- Document in `docs/DEPLOYMENT.md`: enable the Email provider; edit the "Magic Link" template to show
  `{{ .Token }}`; set code expiry; set custom SMTP to Brevo; set the auth email rate limit within Brevo's 300/day.
- Keep the Supabase session only in `st.session_state`; refresh tokens before expiry; sign out after
  `SESSION_IDLE_MINUTES` idle; logout button in the sidebar. (A browser refresh may require signing in
  again — acceptable; say so in the user guide.)
- **First sign-in → onboarding form:** full name, designation, organisation, department, State/UT (or
  "Takshashila / Other"), email (read-only from the auth session), purpose of use (Drafting State policy /
  Review of draft / Research / Training / Other + text), requested role, acceptance of the privacy notice
  (version + timestamp). Creates `users` (status `pending`) and `access_requests`.
- **Admin approval required** before any workspace access. Addresses in the `ADMIN_EMAILS` secret are
  auto-approved as `admin`.
- Roles, enforced in the **service layer** (not just hidden UI), with a test per row:

  | Role | Can | Cannot |
  |---|---|---|
  | `admin` | approve/suspend users, telemetry, backups, manage sources/requirements/clause library | edit a State's answers |
  | `analyst` | create assessments, assign items, run engines, preview | confirm for a State; verify own submissions |
  | `state_representative` (one `state_code`) | answer, upload evidence, select/deselect gaps, comment, **confirm**, download | see other States |
  | `reviewer` (scoped) | verify/return evidence, resolve disputes, set legal statuses | confirm |
  | `viewer` (scoped) | read only | any write |

### WS-D  Usage tracking: who, from where, for what
- **Who:** the authenticated user record.
- **For what:** purpose at onboarding + a one-click purpose confirmation at the start of each session.
- **From where:** declared organisation/department/State; plus client IP from request headers if the
  installed Streamlit exposes them (`st.context.headers`, first `X-Forwarded-For` value), stored
  **truncated** (IPv4 last octet zeroed, IPv6 to /48), plus user-agent. Unavailable → NULL. No third-party
  geolocation; never guess a location.
- Events in `usage_events`: login, logout, onboarding_submitted, access_approved/rejected,
  assessment_created, item_answered (id only), evidence_uploaded, evidence_verified,
  gap_selection_changed, preview_opened, version_confirmed, confirmation_invalidated, deliverable_exported,
  copilot_query (no text), llm_polish (accepted/rejected), backup_downloaded.
- **Admin dashboard:** filters (date, State/UT, organisation, role, purpose, event); users by State, active
  users per week, exports per State, purposes; CSV export; approve/suspend; LLM budget used today;
  database and storage usage gauges; last backup date.
- **Privacy notice** (`docs/PRIVACY_NOTICE.md`, rendered in-app, marked "to be reviewed by Takshashila
  before launch"): what is collected, why, retention, who sees it, deletion requests, contact. Admin action
  to delete/anonymise a user's personal data on request; purge telemetry older than the retention period.

### WS-E  Questionnaire v2 engine
- `content/questionnaire_v2.yaml` generated from `docs/specs/policy_toolkit_questions_updated_4.md`, then
  checked line by line: item id, dimension, text, type (`single|multiple|table|ranked|text`), options in
  the **exact printed order**, "Ask if" as a small safe expression (no `eval`), table schemas, help text,
  glossary terms. Test: items 1.1–6.8 all present, options and rules match the spec.
- Every question allows `Do not know`, and `Not applicable` with a required justification where sensible.
- Evidence panel per answer: type (Act, Rules, Gazette notification, Government Order, Office Memorandum,
  Cabinet decision, Official web page, Uploaded document, Official statement, Self-declared), title, issuer,
  date, URL, page/clause, excerpt (≤300 chars), optional upload.
- Uploads: size limit; MIME by content; SHA-256 on arrival; stored in the **private** Supabase bucket under
  `assessment/<id>/<sha256>`; downloads via short-lived signed URLs only for authorised users; warning not
  to upload personal or beneficiary-level data.
- Conditional display, autosave, save/resume, "last edited by/at", glossary tooltips and a Glossary page.

### WS-F  Evidence verification
- Reviewer queue for `documented_unverified` and `self_declared`; Verify (H for Act/Gazette/G.O./
  notification, M for official web page) or Return with a note.
- Conflicting answers to the same item/row → `disputes` row, never overwrite; excluded from scoring until resolved.
- `review_by` default 12 months; expired weighs 0.

### WS-G  Scoring (deterministic, rubric-driven)
- `content/rubric_v1.yaml` per item: `ordinal | count | highest | table_mean | not_scored` + option
  ladder (from the design document's item mapping). Ranked items 1.9, 2.8, 3.8, 4.8, 5.9, 6.8 and items
  2.2, 3.2, 6.3 are `not_scored`.
- Per dimension: score 0–100, coverage, evidence quality (1.0 / 0.75 / 0.4 / 0), **claimed** and
  **evidenced** scores; equal-weight composite (weights in the rubric file).
- Tier (Emerging < 40, Developing 40–70, Advanced ≥ 70) on the **evidenced** composite, published only if
  coverage ≥ 0.70 and evidence quality ≥ 0.60 per dimension; else "provisional" / "insufficient evidence".
  Thresholds configurable.
- Retire the 24-question `READINESS_QUESTIONS` and the 5-boolean legal components (note in CHANGELOG).

### WS-H  Gap identification and selection (confirmed decisions §4)
- `content/gap_rules.yaml`: per item, the values that establish an **absent capability or arrangement**,
  gap code, severity, implications, proposed intervention (clause/action ids), and binding-obligation link.
- Applicable absence → gap `identified` (or `reported_absence` if self-declared); show implications and
  intervention and ask exactly: **"Would you like to address this gap in the current policy?"**
  - Yes → include clause and/or roadmap action.
  - No → keep the gap in the Assessment Report as **"Not selected"**; exclude optional interventions.
  - Binding legal obligation → also listed under **"For legal review"** with: "Choosing not to address this
    gap does not remove the obligation or establish compliance."
  - Do not know → `data_required` + Data Request; no substantive gap.
  - Not applicable (justified) → excluded; no gap.
- `gaps` and `gap_selections` stored separately; any selection change invalidates confirmation.

### WS-I  Legal and Regulatory Alignment Register
- Seed `sources` and `requirements` from `content/sources.yaml` / `content/requirements.yaml` using
  **Appendix A**; `clause_ref` stays NULL until a human reads the primary text.
- Statuses: Aligned, Partially aligned, Conflicting (reviewer only, both texts quoted), Not addressed,
  Insufficient evidence, Not applicable (reviewer only, reason). Engine proposes; reviewer confirms.
- Output: requirement table, counts by status, unresolved issues, "For legal review". **No percentage score.**
- Warn at export if any cited source's `checked_on` is older than 180 days.

### WS-J  Clause library and policy builder
- `content/clauses/*.yaml` (one per section): `clause_id`, `section`, `trigger`, `variants`
  (establish/formalise/strengthen), `template` with typed slots (`{agency_name:evidence(1.1)}`),
  `aligns_with`, `optional`, `action_ids`, `status`.
- 15 sections: title, preamble & legal basis; definitions; vision & objectives; guiding principles;
  institutional framework; data governance; SDI, standards & metadata; technology, platforms, positioning &
  hosting; data sharing, classification, licensing, privacy & security; capacity building; applications,
  citizen services, inclusion & disaster risk; enterprise & partnerships; financing (amounts only if
  evidenced); implementation, monitoring, review & sunset; annexures.
- The institutional chapter may describe what an instrument would need to contain; it must **never**
  contain operative order language ("It is hereby ordered", "In exercise of the powers conferred",
  "G.O. No.", "Government Order No."). A test scans every generated deliverable for these phrases.

### WS-K  Implementation Roadmap
- Actions only from **selected** gaps; Year 1/2/3/5 indicative phases; owner types; dependencies (never
  before a dependency); KPI definitions; baselines from evidence or NULL; **targets blank**.
- Where an order may be needed: flag + `relevant_authority_type` only — no order text.

### WS-L  Review workflow (confirmed decisions §3)
Visible stepper:
1. **Complete assessment** — responses, evidence, gap decisions; meter of answered / documented / verified.
2. **Check-in / preview** — complete proposed policy with citations, selected interventions, outstanding
   issues; every paragraph links back to its source question.
3. **Edit and regenerate** — answers preserved; recompute only affected outputs (item → rule → clause →
   action dependency map); show a change summary.
4. **Confirm and generate** — by a `state_representative` of that State, with the checkbox: "I confirm the
   contents of this toolkit-generated draft. I understand this is not formal government approval or
   adoption." Store `content_hash`; generate all six deliverables from the confirmed version; label FINAL DRAFT.
5. **Download and amend** — editable DOCX (Word heading styles, numbered clauses, real footnotes); the
   confirmed version stays immutable.
- Any change to an input affecting confirmed content → `invalidated_at`, banner, re-confirmation required.

### WS-M  The six deliverables
| Deliverable | Contents | Formats |
|---|---|---|
| State Geospatial Assessment Report | claimed vs evidenced readiness, coverage, evidence quality, tier or insufficient evidence, all gaps with selection status, barriers, "For legal review" | DOCX, PDF |
| Draft State Geospatial Policy | 15 sections, footnotes, selected interventions, placeholders, label | DOCX (editable), PDF, MD |
| Legal and Regulatory Alignment Register | instruments, requirements, status, quoted text, unresolved issues, disclaimer | XLSX, PDF |
| Geospatial Data and Institutional Register | custodianship (1.8), foundational datasets (2.5), authoritative sources (2.6), systems & platforms (2.2, 3.x), standards (2.3/2.4) | XLSX, PDF |
| Implementation Roadmap | selected actions, owner types, dependencies, indicative timelines, KPIs (blank targets), orders that may be required (authority type only) | XLSX, PDF |
| Evidence and Consultation Annex | evidence ledger, data requests, consultation comments, revision history, glossary | XLSX, PDF |
- Every XLSX row has `status`, `confidence`, `source_id`. Plus `package.json` and a ZIP with `MANIFEST.txt`
  (SHA-256 per file, app/rubric/questionnaire versions, confirmed version hash, timestamp).
- Generate exports in memory and stream them to the user; store only hashes and metadata (saves storage).
- Retire/merge old pages (boolean compliance checker, 11-section drafter, generic roadmap); keep State
  context, India map, Best practices, Copilot — adapted.

### WS-N  LLM: Groq `openai/gpt-oss-120b` on the free plan
- Server-side key only. Check the installed `groq` SDK and Groq docs for this reasoning model's parameters.
- Uses: (1) **clause polish**, on demand per section, never automatic for the whole document;
  (2) **Copilot RAG** — answer only from retrieved framework passages with passage ids, else exactly
  "Data not available in the framework."
- `services/factcheck.py`: numbers, dates, URLs, capitalised multi-word names and clause references in the
  output must exist in the input or evidence store; locked tokens unchanged; otherwise reject and keep
  template text.
- Budget controls from Part 2: global and per-user daily caps, RPM throttle, token cap per request,
  `llm_cache`, 30 s timeout, 2 retries with backoff on 429/5xx honouring `retry-after`, clear UI message
  ("AI polishing unavailable today — template text used"). Show remaining budget to admins.
- Never used for scoring, gaps, legal status, registers or KPIs.

### WS-O  Seed data and authenticity
- Keep existing seed CSVs and their NULL discipline; add Appendix A sources. Extend
  `tests/test_data_authenticity.py`: every source has URL + `checked_on`; no seed value without a source id.

### WS-P  UI/UX
- Sidebar: Home · My assessments · stepper (Assess → Gaps & selection → Preview → Confirm → Downloads) ·
  Legal register · Registers · Evidence queue · Copilot · State context · India map · Best practices ·
  Glossary · Privacy notice · Admin.
- Status chips, evidence meter per dimension, clear empty states, accessible contrast, no meaning by
  colour alone. Escape all user text rendered with `unsafe_allow_html`.

### WS-Q  Security
- Service-layer authorisation on every read/write (tested); SQLAlchemy parameterised queries only;
  service-role key never sent to the browser or logged; private storage bucket with signed URLs;
  upload validation; pinned `requirements.txt` + `requirements-dev.txt`; `ruff`, `bandit`, `pip-audit`
  clean at medium+; no secrets in logs; user-facing errors scrubbed.

### WS-R  Tests and CI (GitHub Actions, free for public repos)
Tests (all passing): questionnaire spec; no NULL as zero; evidenced tier; selection does not change
score; gap rules; binding obligation flag; placeholder on NULL; self-declared attribution; no Government
Order phrases; FINAL DRAFT label; confirmation invalidation; LLM fact check (mocked Groq); LLM budget caps
and cache; targets blank; owner types; auth role matrix and cross-State denial; telemetry (no answer text,
IP truncated, NULL when absent); exports (DOCX opens with python-docx, XLSX with openpyxl, ZIP checksums);
golden package for Testland; data authenticity; RLS enabled (Postgres-only, skipped without
`TEST_DATABASE_URL`).
Workflows: `ci.yml` (ruff, bandit, pip-audit, pytest with coverage ≥ 80% on `core/` and `services/`) and
`keepalive.yml` (Part 2). Neither may print secrets.

### WS-S  Documentation and deployment
- `README.md`, `docs/USER_GUIDE.md` (State representatives, step by step), `docs/ADMIN_GUIDE.md`
  (approvals, telemetry, backups, budgets, retention), `docs/DEPLOYMENT.md`, `docs/PRIVACY_NOTICE.md`,
  `docs/METHODOLOGY.md`, `CHANGELOG.md`, `__version__ = "2.0.0"` in footer and exports.
- `docs/DEPLOYMENT.md` must give click-by-click steps for:
  1. Supabase: create project (Mumbai region if offered), copy URL/anon/service-role keys and the pooler
     connection string, create private bucket `evidence`, run migrations, confirm RLS.
  2. Brevo: free account, verify sender, create SMTP key; Supabase Auth → custom SMTP; OTP email template.
  3. Groq: create key; check the organisation's limits page; set budgets.
  4. Streamlit Community Cloud: deploy `app.py` from `main`; paste secrets; Python version.
  5. GitHub: add `SUPABASE_DB_URL` repository secret for the keep-alive workflow.
  6. First admin sign-in, approving the first State representative, and the weekly backup routine.
- Keep the Dockerfile working for self-hosting, with migrations and a health check.

---

## PART 5 — End-to-end acceptance scenario (before pushing)

Run locally first (`APP_ENV=local`, SQLite, local storage, dev bypass for this run only); then repeat steps
1–3 and 8 against the real Supabase project if credentials are in `.streamlit/secrets.toml`.
1. Admin signs in → approves a `state_representative` and a `reviewer` for **Testland (fictional)**.
2. Representative onboarding (purpose: Drafting State policy) → events logged, IP truncated or NULL.
3. Representative answers all 50 items with a mix: uploaded fictional PDF, documented URL, self-declared,
   Do not know, Not applicable with justification.
4. Reviewer verifies two records; one dispute is created.
5. Gaps page: select some, deselect one optional and one binding gap; scores unchanged.
6. Preview: citations, placeholders, "For legal review", back-links work.
7. Change one answer → regenerate → change summary → confirm.
8. Six deliverables + `package.json` + ZIP; open each programmatically; check labels, footnotes,
   placeholders, blank targets; run the order-phrase scan.
9. Edit an answer → confirmation invalidated → banner.
10. Admin dashboard shows the events filtered by `TL`; CSV export; storage/DB gauges; backup download works.
11. LLM off → full output from templates. LLM mocked with a bad answer → rejected and logged. Budget at 0 →
    polishing disabled with the message.
Record pass/fail per step in `docs/PROGRESS.md` and the PR.

---

## PART 6 — Git, push, hand-over

1. Confirm `.gitignore` covers `.env`, `.streamlit/secrets.toml`, `*.db`, `uploads/`, `storage/`, `backups/`,
   `.venv/`, `__pycache__/`, coverage files. `git status` — nothing secret or data-bearing staged. Scan
   staged files for key-like strings and real email addresses before each commit.
2. `ruff check .`, `bandit -r core services pages_modules exporters`, `pip-audit`, `pytest -q`.
3. `git push -u origin feature/v2-evidence-auth`.
4. Open a PR into `main` (`gh pr create` if available, else print the compare URL) titled
   **"v2: evidence-backed policy package, Supabase auth, usage tracking"** with: summary, workstream
   checklist, acceptance results, migrations, secrets list, free-tier limits and their effects, known
   limitations, Appendix B items.
5. **Do not merge or deploy.** Finish by printing the PR URL, every secret the owner must set (Streamlit
   secrets and the GitHub repository secret), and the go-live steps from `docs/DEPLOYMENT.md`.

---

## Appendix A — Verified sources to seed (`content/sources.yaml`), checked 8 Dec 2026
`clause_ref` stays NULL until a human reads the primary text. Add no source without a human-checked URL.

| id | Title | Issuer / date | URL | binding |
|---|---|---|---|---|
| NGP2022 | National Geospatial Policy, 2022 | DST, S.O. 6095(E), 28 Dec 2022 | https://surveyofindia.gov.in/UserFiles/files/National%20Geospatial%20Policy.pdf | policy |
| GUIDE2021 | Guidelines for acquiring and producing Geospatial Data and Geospatial Data Services including Maps | DST, 15 Feb 2021 | https://onlinemaps.surveyofindia.gov.in/GeospatialGuidelines.aspx | yes |
| NDSAP2012 | National Data Sharing and Accessibility Policy | DST, Gazette 17 Mar 2012 | https://dst.gov.in/national-data-sharing-and-accessibility-policy-0 | policy |
| GODL2017 | Government Open Data License – India | MeitY, 10 Feb 2017 | https://data.gov.in/sites/default/files/Gazette_Notification_OGDL.pdf | licence |
| DPDP2023 | Digital Personal Data Protection Act, 2023 and DPDP Rules, 2025 (phased) | MeitY; Rules notified Nov 2025 | https://pib.gov.in/PressReleasePage.aspx?PRID=2190655 | yes |
| CERTIN2022 | CERT-In Directions under s.70B(6) IT Act | 28 Apr 2022 | https://pib.gov.in/PressReleasePage.aspx?PRID=1820904 | yes |
| NFDS2026 | National Framework for Data Sharing within and outside Government | Committee of Secretaries, 15 May 2026 | https://negd.gov.in/ndg/ | policy |
| BIS-LITD22 | BIS LITD 22 geospatial standards (IS 16439, IS 16554, IS 13393) | BIS | https://services.bis.gov.in/php/BIS_2.0/bisconnect/pow_new/Pow/download_pow_pdf_dept_commtt/66/330 | standard |
| SOI-CORS | Survey of India CORS network | SoI / DST | https://dst.gov.in/node/7365 | no |
| ULPIN | ULPIN (Bhu-Aadhaar) under DILRMP | DoLR | https://dolr.gov.in/ulpin/ | no |
| DIGIPIN | DIGIPIN | Department of Posts | https://indiapost.gov.in/VAS/Pages/digipin.aspx | no |
| GATISHAKTI | PM GatiShakti NMP and State Master Plans | DPIIT / BISAG-N | https://pib.gov.in/PressReleasePage.aspx?PRID=2322164 | no |
| ABDB | Administrative Boundary Data Base (Lok Sabha USQ 742, 4 Feb 2026) | DST | https://eparlib.sansad.in/bitstream/123456789/3020527/1/AU742_TOhSXh.pdf | no |
| DST-WP-2026 | White Paper: India's Geospatial Capacity Building Strategy | DST, Oct 2026 | https://www.dst.gov.in/static/uploads/2026/11/e8d0733cd9924a0e8d24441ce5217abe.pdf | advisory |
| UN-IGIF | UN-IGIF Implementation Guide | UN-GGIM, Mar 2023 | https://ggim.un.org/UN-IGIF/documents/Solving_the_Puzzle_FINAL_17Mar2023.pdf | reference |

Best Practices page only (never a State's own evidence): Delhi Geo-Spatial Data Infrastructure Act, 2011
(https://www.indiacode.nic.in/bitstream/123456789/13623/1/gsdl_act.pdf); Andhra Pradesh G.O. Ms. No. 6,
ITE&C, 17 Mar 2026 (https://apsac.ap.gov.in/wp-content/uploads/2026/03/2026ITC_40920_MS6_E.pdf).

## Appendix B — Not yet verified (open items; never hard-code as fact)
- NGP 2022 clause numbers and its national fundamental data themes table with lead agencies.
- DST's list of sensitive attributes under the 2021 Guidelines.
- DPDP Rules phase dates beyond Phase I.
- MeitY cloud empanelment / data-location rules (item 3.2).
- NDMA guidance on GIS for disaster risk (item 6.6).
- Rubric ladders, 70% coverage and 0.6 evidence-quality thresholds — Geospatial Programme to confirm.
- Privacy notice text — Takshashila to review before launch.
- Groq free-plan limits for the organisation (confirm on the limits page; the docs page showed 100 requests/day on 14 Dec 2026).
