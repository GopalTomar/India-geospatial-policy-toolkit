# Changelog

## Unreleased — administrator user management

### Added
- Administration → **User management**: every account with search and role, status and
  State/UT filters, registration date and last sign-in; per-account **Edit role**,
  **Update permissions** (State/UT access), **Suspend** (with reason) and **Reactivate**,
  each with a confirmation step; **View details** and per-account history.
- **Pending approvals** tab with confirmed rejection and optional notes; rejected accounts
  can be approved later.
- **Audit log** tab backed by a new append-only `admin_audit_log` table (migration 0007):
  acting administrator, account, role/status/State-UT before and after, reason, time.
- Database guard: a trigger refuses any update that would leave no approved administrator;
  CHECK constraints on `users.role` / `users.status` for new writes.

### Fixed
- A returning user whose Supabase sign-in record had been re-created was sent to
  onboarding and then hit a duplicate-email database error. The existing account is now
  found by verified email; no duplicate is created and nobody re-registers.
- Administrative services re-read the acting administrator from the database, so a stale
  or tampered actor cannot change accounts; an administrator cannot change their own role
  or status, or remove the last active administrator.
- Approving or rejecting now checks the account's current status (an approved account can
  no longer be "rejected" from a stale screen).
- An address added to `ADMIN_EMAILS` after its owner registered is promoted at the next
  sign-in while still pending (never when suspended or rejected).
- Clearer sign-in screens for pending, suspended, rejected and deleted accounts.

## 2.0.0 — unreleased (branch `feature/v2-evidence-auth`)

### Added
- Sign-in with an emailed one-time code (Supabase Auth), onboarding, administrator approval,
  roles and State/UT scoping enforced in the service layer.
- Usage tracking (who, for what, from where) with an administrator dashboard, backups and
  a privacy notice.
- Questionnaire v4 (50 items) with conditional questions, "Do not know" / "Not applicable",
  evidence for every answer, private uploads and a glossary.
- Evidence review: verify or return, expiry after 12 months, disputes between respondents.
- Rubric-driven scoring (`content/rubric_v1.yaml`, pending Geospatial Programme review):
  claimed and evidenced scores, coverage and evidence quality per dimension; a tier is
  published only on the evidenced composite when every dimension meets the thresholds.
- Gap identification and selection, Data Request list, Legal and Regulatory Alignment
  Register, clause library and deterministic policy builder, implementation roadmap, and the
  review-and-confirm workflow with invalidation.
- The six deliverables (Assessment Report, Draft Policy, Legal Register, Data and
  Institutional Register, Roadmap, Evidence and Consultation Annex) in DOCX/PDF/MD/XLSX, with
  package.json and a ZIP manifest of SHA-256 checksums.
- Optional AI (Groq `openai/gpt-oss-120b`, server-side key): per-section wording polish with
  a fact check and the State's acceptance, and Policy Copilot answers that cite framework
  passages; daily, per-user and per-minute budgets with full template fallback.
- Navigation stepper (Assess → Gaps and selection → Preview → Confirm → Downloads) with status
  in words, My assessments and Registers pages, evidence meters and accessible status chips.
- Security hardening: authorisation checks on every service function (tested), redaction of
  secrets in logs, scrubbed error screens, pinned dependencies, ruff/bandit/pip-audit clean.
- Golden Testland package, AppTest smoke run of every page for every role, CI workflow
  (lint, security checks, tests with coverage gate, Docker image check) and a Supabase
  keep-alive workflow.
- Documentation: user guide, administrator guide, deployment guide (free tiers only) and
  methodology (pending Geospatial Programme review).

### Changed
- Dockerfile: Python 3.12, pinned requirements, non-root user, migrations at start and a
  Python-based health check.
- India map: CartoDB Light/Dark base layers removed (CartoDB tiles now need an API key).

### Removed
- The v1 24-question self-rated readiness assessment (`READINESS_QUESTIONS`) and its
  capacity tiers, replaced by the 50-item questionnaire and rubric scoring.
- The v1 five-yes/no legal compliance checker (`LEGAL_COMPONENTS`) and its percentage
  score; legal alignment is reported requirement by requirement, without a percentage.
- v1 pages built on that flow: Readiness Assessment, Legal Compliance Checker, Gap
  Analysis, Roadmap Generator, Policy Drafting Tool, Policy Package Exporter, Guided
  Workflow, State Benchmarking, Citizen Impact Planner, Entrepreneurship Explorer.
  Their v2 replacements are the gaps page, legal register, policy builder, roadmap and the
  six deliverables. State Benchmarking is recorded as a future feature using
  evidenced scores only.
- The user-pasted AI key; AI polishing uses a server-side key only.
- v1 self-assessments stored locally are not migrated (they were self-rated).
- Hand-assigned State ratings without a documented source (major industries; tourism,
  startup and digital-governance strength) — now NULL until sourced.
- The v1 Markdown/DOCX/PDF exporters (`exporters/*_exporter.py`), replaced by the
  deliverable writers.
