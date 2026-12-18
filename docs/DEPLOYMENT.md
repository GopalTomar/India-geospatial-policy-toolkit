# Deployment — State Geospatial Policy Toolkit v2

Everything below runs on free tiers: **Supabase** (database, sign-in, private file storage),
**Brevo** (sign-in emails), **Groq** (optional AI), **Streamlit Community Cloud** (hosting)
and **GitHub Actions** (CI and keep-alive). None of them needs a payment method for this
setup. Never add one: if a service asks for a card, stop and choose the free option.

> Dashboard labels below were checked in December 2026. Providers rename menus from time to
> time; if a label differs, look for the same setting nearby.

**Order of work:** 1 Supabase → 2 Brevo (and Supabase SMTP) → 3 Groq (optional) →
4 run the migrations → 5 Streamlit Community Cloud → 6 GitHub secret → 7 first sign-in.

Keep every key in a password manager. Never paste a key into an issue, a chat, a commit,
a screenshot or the app's own pages.

---

## 1. Supabase (database, sign-in, storage)

1. Go to <https://supabase.com>, sign in with GitHub, click **New project**.
   - **Organization:** your free organisation. **Plan:** Free.
   - **Project name:** e.g. `geo-policy-toolkit`.
   - **Database password:** click **Generate a password**, save it in your password manager.
   - **Region:** *South Asia (Mumbai)* if offered, otherwise the nearest region.
   - Click **Create new project** and wait until it is ready.
2. **Keys.** Open **Project Settings → API Keys**.
   - Copy the **Project URL** (Project Settings → Data API, or the URL shown on the home
     page): it becomes `SUPABASE_URL`.
   - Copy the **anon / publishable** key → `SUPABASE_ANON_KEY`.
   - Copy the **service_role / secret** key → `SUPABASE_SERVICE_ROLE_KEY`.
     It is used only on the server (file storage) and must never be shown to anyone. The
     app refuses to start if the two keys are swapped.
3. **Database connection string.** Click **Connect** (top bar) → **Connection string** →
   choose the **Session pooler** (port 5432; works from IPv4-only hosts such as Streamlit
   Community Cloud). Copy the URI and replace `[YOUR-PASSWORD]` with the database
   password → `DATABASE_URL`. It looks like
   `postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`.
   (The transaction pooler on port 6543 also works: the app disables prepared statements.)
4. **Private storage bucket.** **Storage → New bucket** → name `evidence` →
   leave **Public bucket** switched **off** → **Create**. Set `SUPABASE_STORAGE_BUCKET = "evidence"`.
   Files are read only through short-lived signed links created by the app.
5. **Email sign-in with a code.**
   - **Authentication → Sign In / Providers → Email:** enabled. Turn **Confirm email** on.
     Set **Email OTP Length** to **6** (the app asks for exactly 6 digits) and
     **Email OTP Expiration** to `600` seconds (10 minutes) or less.
   - **Authentication → Sign In / Providers → User Signups:** allow new users to sign up
     (people become *pending* in the toolkit until an administrator approves them).
   - **Authentication → Emails → Templates → Magic Link:** replace the body so that it
     sends the code (the app does not use links):

     ```html
     <h2>Your sign-in code</h2>
     <p>Your code for the State Geospatial Policy Toolkit is:</p>
     <p style="font-size:24px;font-weight:bold;letter-spacing:4px">{{ .Token }}</p>
     <p>It expires in 10 minutes. If you did not ask for it, ignore this email.</p>
     ```
     Use subject `Your sign-in code`. Do the same for the **Confirm signup** template
     (first sign-in of a new address).
   - **Authentication → URL Configuration → Site URL:** the app's URL from step 5
     (you can come back to this after deploying).
6. **Row-level security.** Migrations (step 4) switch RLS **on** for every table with no
   policies, so the public API cannot read them; the app reaches the database only through
   `DATABASE_URL`. After step 4, check **Database → Tables**: every table shows **RLS enabled**.

## 2. Brevo (sign-in emails)

Supabase's built-in email is limited to a few messages per hour; Brevo's free plan sends
up to 300 emails a day.

1. Create a free account at <https://www.brevo.com> (no card needed for the free plan).
2. **Senders, Domains & Dedicated IPs → Senders → Add a sender:** a name such as
   `State Geospatial Policy Toolkit` and an organisation mailbox you control. Click the
   verification link Brevo sends. (Verifying the whole domain under **Domains** gives
   better delivery; it needs DNS access.)
3. **SMTP & API → SMTP → Generate a new SMTP key.** Name it `supabase-auth`. Copy the key
   once; note the **SMTP server** (`smtp-relay.brevo.com`), **Port** (`587`) and **Login**
   shown on the same page.
4. In Supabase: **Project Settings → Authentication → SMTP Settings → Enable custom SMTP**:
   - Sender email: the verified sender; Sender name: `State Geospatial Policy Toolkit`.
   - Host `smtp-relay.brevo.com`, Port `587`, Username = the Brevo **Login**,
     Password = the SMTP key. **Save**.
5. **Authentication → Rate Limits:** set *emails sent per hour* to a value within Brevo's
   daily allowance (for example `30`). The app adds its own limit: one code per address per
   minute and five per hour.
6. Test: sign in to the deployed app with your own address and check the code arrives.

The Brevo SMTP key lives only in Supabase. The toolkit itself never needs it.

## 3. Groq (optional AI polishing and Copilot)

The toolkit is complete without AI. Skip this section to run with AI off.

1. Sign in at <https://console.groq.com> → **API Keys → Create API Key** → name
   `geo-policy-toolkit` → copy it → `GROQ_API_KEY`.
2. Open **Settings → Limits** and note the free limits for `openai/gpt-oss-120b`
   (requests per minute and per day, tokens per minute). Set the toolkit's budgets **below**
   them: `LLM_DAILY_REQUEST_BUDGET` (default 80 requests a day for the whole app),
   `LLM_PER_USER_DAILY` (default 10), `LLM_RPM` (default 8), `LLM_MAX_REQUEST_TOKENS`
   (default 6000).
3. `GROQ_MODEL = "openai/gpt-oss-120b"`; `GROQ_FALLBACK_MODEL` may stay empty.

When a budget runs out, users see "AI polishing unavailable today — template text used"
and everything continues with template wording.

## 4. Run the database migrations (once, then after each upgrade)

From your own computer (Windows PowerShell), in the repository folder:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:APP_ENV = "production"
$env:DATABASE_URL = Read-Host "Paste the Supabase pooler URI"
.venv\Scripts\python.exe scripts\migrate.py
Remove-Item Env:DATABASE_URL
```

It prints only revisions, for example `Database schema: empty -> 0007 (head 0007)`.
The app never changes the schema itself; it shows an error until migrations are current.

**Upgrading an existing deployment to 0007 (user administration).** Migration 0007 adds
the append-only `admin_audit_log` table (RLS on, no API access), a database trigger that
refuses to leave the toolkit without an approved administrator, and CHECK constraints on
`users.role` / `users.status` for new writes (`NOT VALID`: existing rows are neither
checked nor rewritten). Nothing is dropped and no user record or id changes. Deploy the
new code, then run `scripts/migrate.py` straight away (the app shows the "schema is not up
to date" screen between the two). It should print `0006 -> 0007`. If you cannot run the
script, paste `docs/sql/0007_user_admin_controls.sql` into the Supabase **SQL Editor** and
run it once; it refuses to run unless the database is at 0006. No new secrets are needed.

## 5. Streamlit Community Cloud (hosting)

1. Go to <https://share.streamlit.io>, sign in with GitHub, **Create app → Deploy a public
   app from GitHub**.
2. Repository `GopalTomar/India-geospatial-policy-toolkit`, branch **`main`** (after the
   v2 pull request is merged), main file `app.py`. Choose an app URL.
3. **Advanced settings:** Python version **3.12**. In **Secrets**, paste the block below
   with your values (the template is `.streamlit/secrets.toml.example`):

   ```toml
   APP_ENV = "production"
   SUPABASE_URL = "https://<project-ref>.supabase.co"
   SUPABASE_ANON_KEY = "<anon / publishable key>"
   SUPABASE_SERVICE_ROLE_KEY = "<service_role / secret key>"
   DATABASE_URL = "<session pooler URI with password>"
   SUPABASE_STORAGE_BUCKET = "evidence"
   ADMIN_EMAILS = "<first administrator's official email>"
   PRIVACY_NOTICE_VERSION = "<version label of the reviewed notice, e.g. 2027-01>"
   # optional
   GROQ_API_KEY = ""
   GROQ_MODEL = "openai/gpt-oss-120b"
   LLM_DAILY_REQUEST_BUDGET = "80"
   LLM_PER_USER_DAILY = "10"
   LLM_RPM = "8"
   LLM_MAX_REQUEST_TOKENS = "6000"
   TELEMETRY_RETENTION_DAYS = "365"
   MAX_UPLOAD_MB = "10"
   SESSION_IDLE_MINUTES = "60"
   ```
   Never set `DEV_AUTH_BYPASS` in production: the app refuses to start with it.
4. **Deploy.** If anything required is missing or unsafe, the app shows a list of the
   problems by name (never the values) and stops. Fix the secrets and reboot the app.
5. Put the app URL into Supabase → **Authentication → URL Configuration → Site URL**.

Streamlit Community Cloud's disk is temporary: the app keeps nothing there. All data is in
Supabase. Apps sleep after a period without visitors and wake on the next visit.

## 6. GitHub (keep-alive)

Free Supabase projects pause after a week without activity. The workflow
`.github/workflows/keepalive.yml` runs `SELECT 1` every second day.

1. GitHub repository → **Settings → Secrets and variables → Actions → New repository
   secret**. Name `SUPABASE_DB_URL`, value = the same pooler URI as `DATABASE_URL`.
2. **Actions → Supabase keep-alive → Run workflow** once; it should print `ok`.
3. GitHub disables scheduled workflows after 60 days without repository activity. If that
   happens, open **Actions → Supabase keep-alive → Enable workflow**.

## 7. First sign-in and first approvals

1. Open the app and sign in with the address in `ADMIN_EMAILS`. Complete the onboarding
   form; that account is approved as **Administrator** automatically.
2. Ask the first State representative to sign in and submit the onboarding form.
3. **Administration → Access requests:** check the person and their organisation, choose
   the role and the State/UT, **Approve**. They can work immediately.
4. Set up the weekly backup routine (see `docs/ADMIN_GUIDE.md` → Backups).

## Self-hosting with Docker (alternative to Streamlit Community Cloud)

```powershell
docker build -t geo-policy-toolkit .
docker run -p 8501:8501 --env-file .env geo-policy-toolkit
```

`.env` holds the same keys as the Secrets block (see `.env.example`); it is git-ignored and
excluded from the image. The container applies migrations at start, then serves the app on
<http://localhost:8501>. Its health check calls Streamlit's `/_stcore/health`.

## Secrets checklist

| Where | Name | Required |
|---|---|---|
| Streamlit secrets | `APP_ENV` = `production` | yes |
| Streamlit secrets | `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | yes |
| Streamlit secrets | `DATABASE_URL`, `SUPABASE_STORAGE_BUCKET` | yes |
| Streamlit secrets | `ADMIN_EMAILS`, `PRIVACY_NOTICE_VERSION` | yes |
| Streamlit secrets | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_FALLBACK_MODEL`, `LLM_*` budgets | optional |
| Streamlit secrets | `TELEMETRY_RETENTION_DAYS`, `MAX_UPLOAD_MB`, `SESSION_IDLE_MINUTES` | optional (defaults 365 / 10 / 60) |
| Supabase SMTP settings | Brevo SMTP login and key | yes (for reliable sign-in emails) |
| GitHub Actions secret | `SUPABASE_DB_URL` | yes (keep-alive) |

## Free-tier limits and what happens at each

| Service | Free limit (Dec 2026; check the provider) | Effect in the toolkit |
|---|---|---|
| Supabase database | 500 MB | Administration shows usage; warnings at 70% and 90% |
| Supabase storage | 1 GB | Uploads capped at 10 MB each; prefer URLs to uploads |
| Supabase pausing | after 1 week idle | prevented by the keep-alive workflow |
| Brevo | 300 emails/day | sign-in codes stop for the day once used up |
| Groq | per-organisation limits page | app budgets stop AI first; templates are used |
| Streamlit Community Cloud | limited memory per app; sleeps when idle | first visit after sleep takes a minute |
| GitHub Actions | free for public repositories | CI and keep-alive |
