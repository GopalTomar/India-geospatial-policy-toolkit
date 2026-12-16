# Administrator guide

Administrators manage access, watch usage and capacity, take backups and handle privacy
requests. They do not answer assessments, verify evidence or download deliverables: those
belong to State representatives, reviewers, analysts and viewers. The first administrator
is the address in the `ADMIN_EMAILS` secret (see `docs/DEPLOYMENT.md`).

Open **Administration** in the sidebar. It has six tabs.

## 1. Access requests

Everyone who signs in for the first time fills in the onboarding form (name, designation,
organisation, department, State/UT, purpose, requested role, privacy notice). Their account
stays **pending**: they can sign in but see only a waiting screen.

For each request:
1. Check that the person and organisation are genuine (an official email domain helps;
   if in doubt, confirm with the State department by phone or letter).
2. Choose the **Role**:

   | Role | Can do |
   |---|---|
   | State representative | answer the questionnaire for **one** State/UT, add evidence, select gaps, confirm the draft, download |
   | Reviewer | verify or return evidence, resolve disputes, set legal-register statuses, for the assigned States/UTs |
   | Analyst | create assessments, run previews, use AI polishing, download, for the assigned States/UTs |
   | Viewer | read and download, for the assigned States/UTs |
   | Administrator | everything on this page; no assessment content |

3. Choose the **State/UT scope**. A State representative has exactly their own State/UT.
   Reviewers, analysts and viewers may have several.
4. **Approve** or **Reject**. Approval and rejection are recorded in the audit log.

Permissions are enforced in the service layer on every read and write, not just by hiding
buttons; a user cannot reach another State's data by any route.

## 2. Users

Lists every account with role, scope and status. **Suspend** blocks sign-in at once
(their current session ends at the next page load); **Reactivate** restores it. You
cannot suspend yourself.

## 3. Usage

Filters: date range, State/UT, event, role, purpose, organisation. Shows approved users by
State/UT, events in range, exports per State/UT, active users per week, sign-in purposes,
the latest 500 events, and **Download events (CSV)**.

What is recorded: who (user), what (event name and entity id), for what (the purpose
confirmed at sign-in), when, and from where (IP address with the last part removed, and
the browser's user-agent; NULL when the platform does not provide them). Answer text,
evidence content, Copilot questions and AI prompts are **never** recorded.

## 4. Capacity & budget

- **Database** and **Evidence file storage** usage against the free limits (500 MB and
  1 GB), with warnings at 70% and 90%. If storage grows, ask users to cite URLs instead of
  uploading copies of public documents.
- **AI polishing requests used today** against `LLM_DAILY_REQUEST_BUDGET`. When the budget
  is used up, users get template wording and the message "AI polishing unavailable today —
  template text used". Budgets reset at 00:00 UTC.

## 5. Backups (weekly routine)

Supabase's free plan has no automatic backups. Once a week:
1. **Backup → Prepare full backup → Download backup ZIP.** The ZIP holds every table as
   JSON and CSV, a `storage_manifest.json` listing each evidence file with its SHA-256, and
   the backup's own SHA-256 is shown on screen.
2. Store it in a private, access-controlled location (for example an organisational drive
   with restricted sharing). **Never** in the repository, a GitHub artifact, email to
   outsiders or any public place: it contains personal data.
3. Evidence files themselves stay in the Supabase bucket. To copy them too, download the
   `evidence` bucket from the Supabase dashboard (**Storage**) into the same private place.
4. Keep the last few backups; delete older ones in line with the retention period.

The page shows the last backup date and a reminder after 7 days.

**Restoring** (rarely needed): create a fresh Supabase project, run the migrations
(`scripts/migrate.py`), then load the CSV files table by table with the Supabase table
editor's import or `psql \copy`, parents before children (users, assessments, then the
rest). Ask a developer to help; test on a copy first.

## 6. Privacy actions

- **Anonymise user** (on the person's request): clears name, email, designation,
  organisation and department, suspends the account, and detaches their usage events and
  sessions (removing IP and user-agent). Assessment content they entered stays, linked only
  to an opaque id, because it belongs to the State's record. Tick the confirmation box
  first. You cannot anonymise your own account.
- **Purge old telemetry:** deletes usage events and session logs older than
  `TELEMETRY_RETENTION_DAYS` (default 365). Run it monthly.

The privacy notice (`docs/PRIVACY_NOTICE.md`) is a draft to be reviewed by Takshashila
before launch. When it changes, raise `PRIVACY_NOTICE_VERSION`; everyone is asked to
accept the new version at their next sign-in.

## Routine checklist

| When | Task |
|---|---|
| Daily (working days) | Access requests |
| Weekly | Backup; glance at Capacity & budget |
| Monthly | Purge old telemetry; review suspended users; check the keep-alive workflow ran (GitHub → Actions) |
| After each release | Run `scripts/migrate.py`, then reboot the app |

## Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| App shows "configuration is incomplete or unsafe" | a secret is missing or wrong | the screen lists the names; fix them in Streamlit secrets, reboot |
| App shows the schema is out of date | migrations not run after an upgrade | run `scripts/migrate.py` (DEPLOYMENT step 4) |
| Sign-in codes do not arrive | Brevo daily limit, sender not verified, or SMTP not set | check Brevo's dashboard and Supabase SMTP settings; check spam folders |
| "Something went wrong on this page … reference ab12cd34" | an unexpected error | find the reference in the Streamlit Cloud logs (Manage app → logs); secrets are redacted there |
| Supabase project paused | keep-alive disabled or failing | GitHub → Actions → Supabase keep-alive → enable / run; restore the project from the Supabase dashboard |
