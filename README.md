# State Geospatial Policy Toolkit

**Version 2.0.0** · Takshashila Institution, Geospatial Programme

A web toolkit in which State/UT representatives answer a 50-item geospatial readiness
questionnaire **with evidence**, and receive a draft policy package in which every
statement can be traced to that evidence, or is visibly marked as missing.

> The toolkit produces **drafts** for a State's own process. It writes no Government Order
> text, and a confirmed package is labelled *FINAL DRAFT — not an approved policy*.

## What it produces — six deliverables

1. **State Geospatial Assessment Report** — claimed and evidenced readiness per dimension,
   coverage, evidence quality, tier only when the evidence supports it, all gaps with the
   State's selection, barriers, items for legal review (DOCX, PDF).
2. **Draft State Geospatial Policy** — 15 sections from a clause library, footnoted to
   evidence, with `[DATA REQUIRED: …]` placeholders where facts are missing (DOCX, PDF, MD).
3. **Legal and Regulatory Alignment Register** — requirement by requirement, no percentage
   score (XLSX, PDF).
4. **Geospatial Data and Institutional Register** (XLSX, PDF).
5. **Implementation Roadmap** — actions from the gaps the State chose to address, years
   1/2/3/5, owners by institution type, KPI targets left blank (XLSX, PDF).
6. **Evidence and Consultation Annex** — evidence ledger, data requests, revision history
   (XLSX, PDF).

Plus `package.json` and a ZIP whose `MANIFEST.txt` lists a SHA-256 checksum per file.

## How it works

Sign in with an emailed one-time code → administrator approves the account → the State
representative answers the questionnaire with evidence → reviewers verify evidence →
the State decides which gaps to address → preview → confirm → download.

Key rules (details in [docs/METHODOLOGY.md](docs/METHODOLOGY.md)):
- Unknown stays unknown: "Do not know" is never scored as zero.
- Evidence changes the wording: Verified → stated with a footnote; documented →
  "According to …"; self-declared → "As reported by the State …".
- An evidenced composite and tier appear only when every dimension has enough evidence.
- Choosing which gaps to address never changes a score.
- Any change after confirmation withdraws the confirmation automatically.
- Optional AI (Groq) only rewords a section, under an automatic fact check and with the
  State's acceptance. The toolkit is complete with AI off.

## Who can do what

| Role | Scope | Main tasks |
|---|---|---|
| State representative | one State/UT | answer, add evidence, select gaps, confirm, download |
| Reviewer | assigned States/UTs | verify or return evidence, resolve disputes, legal statuses |
| Analyst | assigned States/UTs | create assessments, preview, AI polishing, download |
| Viewer | assigned States/UTs | read and download |
| Administrator | — | approvals, usage tracking, capacity, backups, privacy requests |

Permissions are enforced in the service layer on every read and write.

## Run it locally (Windows PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env        # then set APP_ENV=local and, for local sign-in, DEV_AUTH_BYPASS=1
.venv\Scripts\python.exe -m streamlit run app.py
```

Local mode uses SQLite (`data/app.db`) and a local `storage/` folder, applies migrations
automatically, and offers a red-bannered development sign-in with fictional
`@example.org` users. *Testland (fictional)* is available only in local mode.

Try the whole pipeline without the UI:

```powershell
.venv\Scripts\python.exe scripts\sample_testland.py local_samples
```

## Tests and checks

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check .
.venv\Scripts\bandit.exe -q -r core services pages_modules exporters ui -ll
.venv\Scripts\pip-audit.exe -r requirements.txt
```

CI (`.github/workflows/ci.yml`) runs the same checks with a coverage gate of 80% on
`core/` and `services/`, and builds the Docker image. The golden Testland package
(`tests/golden/`) guards the six deliverables against unnoticed change.

## Deploy (free tiers only)

Supabase (database, sign-in, private storage) + Brevo (sign-in emails) + Groq (optional AI)
+ Streamlit Community Cloud (hosting) + GitHub Actions (CI, keep-alive). No payment method
is needed. Step by step: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). A Dockerfile is provided
for self-hosting.

## Documentation

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) — for State representatives
- [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) — approvals, usage, backups, budgets, retention
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — go-live, secrets, free-tier limits
- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — scoring, evidence rules and limits
  (pending Geospatial Programme review)
- [docs/PRIVACY_NOTICE.md](docs/PRIVACY_NOTICE.md) — draft, to be reviewed by Takshashila
- [docs/specs/policy_toolkit_questions.md](docs/specs/policy_toolkit_questions.md) — the questionnaire
- [CHANGELOG.md](CHANGELOG.md)

## Project layout

```
app.py, bootstrap.py, config.py     application shell, start-up checks, settings
ui/                                 sign-in gate, navigation, chips and meters
pages_modules/                      pages (thin: call services, render)
services/                           business logic; every function checks permissions
core/                               database, models, auth, storage, questionnaire, logging safety
content/                            questionnaire, rubric, gap rules, sources, requirements,
                                    clauses, actions, KPIs (YAML)
exporters/                          DOCX (real footnotes), PDF, Markdown, XLSX
migrations/                         Alembic migrations (RLS on Postgres)
scripts/                            migrate, sample Testland package, app smoke test
data/                               seed CSVs (sourced; unknown = NULL), framework texts, GeoJSON
tests/                              pytest suite, golden package
```

## Data authenticity

Seed data carry a source for every value; unknown values are NULL (see
`data/methodology.md`). Test fixtures use only *Testland (fictional)* and `@example.org`
addresses. The repository contains no secrets: keys live in Streamlit secrets, `.env`
(git-ignored) or GitHub Actions secrets.
