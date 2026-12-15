# PROGRESS — v2 build (`feature/v2-evidence-auth`)

Resume guide: read `docs/BUILD_BRIEF.md`, `docs/IMPLEMENTATION_PLAN.md`, then this file. Work one
workstream at a time; `pytest -q` after each; commit and push the branch when green.

## Baseline (15 Dec 2026)
- Python 3.12.10, venv `.venv`, `pip install -r requirements.txt` (v1 requirements).
- `pytest -q` on v1 code: **20 passed**.

## Workstreams

| WS | Scope | Status | Commit | Tests |
|---|---|---|---|---|
| Setup | Specs → Markdown, branch, plan | Done | a23e059 | 20 passed |
| WS-A | Config, secrets, startup self-check | Done | WS-A commit | 41 passed |
| WS-B | SQLAlchemy + Alembic, RLS | Done | WS-B commit | 47 passed, 1 skipped (RLS test needs TEST_DATABASE_URL) |
| WS-C | Supabase OTP auth, approval, roles | Done | WS-C commit | 110 passed, 1 skipped |
| WS-D | Usage tracking, admin dashboard, privacy | Done | WS-D commit | 128 passed, 1 skipped |
| WS-E | Questionnaire v2 engine | Not started | | |
| ⏸ | **Checkpoint: owner reviews questionnaire YAML item by item** | | | |
| WS-F | Evidence verification | Not started | | |
| WS-G | Scoring | Not started | | |
| WS-H | Gaps and selection | Not started | | |
| WS-I | Legal and Regulatory Alignment Register | Not started | | |
| WS-J | Clause library, policy builder | Not started | | |
| WS-K | Implementation Roadmap | Not started | | |
| WS-L | Review workflow | Not started | | |
| WS-M | Six deliverables | Not started | | |
| ⏸ | **Checkpoint: owner reviews sample Testland deliverables** | | | |
| WS-N | LLM (Groq) polish + Copilot, fact check, budgets | Not started | | |
| WS-O | Seed data and authenticity | Not started | | |
| WS-P | UI/UX | Not started | | |
| WS-Q | Security | Not started | | |
| WS-R | Tests and CI | Not started | | |
| WS-S | Documentation and deployment | Not started | | |
| Part 5 | Acceptance scenario | Not started | | |
| Part 6 | Checks, push, PR | Not started | | |

## Decisions
- Commits: author "Gopal Tomar" with the GitHub no-reply address (local git config); no AI attribution lines in commits or the PR.
- Spec handling (owner, 15 Dec 2026): the .docx originals, `docs/specs/confirmed_decisions.md` and `docs/specs/design_document.md` stay local and git-ignored; only `docs/specs/policy_toolkit_questions.md` and `docs/BUILD_BRIEF.md` are committed. The public explanation goes in `docs/METHODOLOGY.md` (WS-S), marked "pending Geospatial Programme review".
- The questionnaire Markdown is named `policy_toolkit_questions.md` (the brief's `policy_toolkit_questions_updated_4.md` name is superseded by the owner).
- Owner checkpoints after WS-E and WS-M; backup push of this branch after every green workstream; never push to `main`; ask before using real Supabase/Brevo/Groq credentials.

## Assumptions
- WS-A: `GROQ_API_KEY` is optional in production (the app is complete with AI off); all other brief keys except budgets/limits are required. The v1 drafter no longer calls the LLM (it wrote prose, which v2 forbids); polishing returns in WS-N.
- WS-A: the self-check flags a browser-facing key that is the service-role key by equality, by the `sb_secret_` prefix, or by the JWT `role` claim.
- Analyst, reviewer and viewer are scoped to an admin-assigned list of State codes; a state_representative has exactly one.
- "Testland (fictional)" (`TL`) is selectable only when `APP_ENV=local` (tests and acceptance run); never in production. The seed CSV stays at 36 rows.
- An extra table `otp_requests` (hashed email + timestamp) enforces the login-code throttle.
- International best-practice summaries in v1 carry no sources; they are kept only with a visible "summary — source not yet verified" label.
- Rubric ladders, thresholds, clause wording and gap rules are design proposals, labelled "pending Geospatial Programme review".
- v1 assessments in a local `data/app.db` are not migrated.

- WS-B: local development (APP_ENV=local) applies migrations automatically at first boot; production never runs DDL from the app and shows a 'run scripts/migrate.py' screen if the schema is behind. The brief's optional in-app admin 'Run migrations' action is not built: admins cannot sign in before the schema exists, so `scripts/migrate.py` is the single path.
- WS-B: RLS migration also revokes table privileges from Supabase's `anon` and `authenticated` roles (defence in depth); the app connects as the owner, which RLS does not restrict.
- WS-B: temporary table `legacy_v1_assessments` keeps the v1 pages working until they are retired; it is removed from migration 0001 before release (nothing has been deployed).
- WS-B: `audit_log` stores assessment-content changes only, never users' personal data, so anonymisation never needs to edit it.

- WS-C: download of deliverables is a read action, allowed to analyst, state_representative, reviewer and viewer within scope (the brief's matrix lists it under state_representative; reading the same content is allowed to the other scoped roles). Admin may read all States but has no write permission on State inputs.
- WS-C: consultation comments are written by the State representative only, as in the matrix.
- WS-C: a user who has submitted onboarding cannot resubmit; an admin decides. Rejected users see a message and may contact the administrator.
- WS-C: when DEV_AUTH_BYPASS is on locally and ADMIN_EMAILS is empty, the fictional admin@example.org is the admin.

- WS-D: telemetry `meta` accepts only short scalars (ids, counts, flags) and rejects keys such as text/answer/query/email, so answer text can never be stored. Events for later features (evidence, gaps, confirmation, exports, LLM) are wired in their workstreams.
- WS-D: storage usage is computed from evidence file sizes recorded at upload (one object per SHA-256 key), not by listing the bucket, to avoid extra API calls.
- WS-D: limits shown are the Supabase Free figures stated in the brief (500 MB database, 1 GB storage).
- WS-D: anonymisation keeps a "Deleted user" row (status suspended) so authorship links in audit history stay valid; email, name, designation, organisation and department are cleared and telemetry is detached.
- WS-D: the privacy notice has placeholders for the retention confirmation and the contact address; it states no address until Takshashila provides one.

## Open questions
- Privacy notice: contact address for deletion requests, retention period confirmation, and data-location requirements (Takshashila to provide).
- International best-practice cases: provide sources or remove?
- Rubric ladders and the 70% / 0.6 thresholds (Appendix B) — Geospatial Programme to confirm.
- Privacy notice text — Takshashila to review before launch.
- Groq organisation limits — confirm on the limits page.

## Future features (not part of v2)
- **State Benchmarking (evidenced scores only)** — compare States/UTs on evidenced, published-tier scores only.

## Acceptance results (Part 5)
_Not run yet._
