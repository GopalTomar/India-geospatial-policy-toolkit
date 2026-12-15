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
| WS-E | Questionnaire v2 engine | Done — checkpoint approved 15 Dec 2026 | WS-E commit + checkpoint changes | 223 passed, 1 skipped |
| ⏸ | **Checkpoint: owner reviews questionnaire YAML item by item** | | | |
| WS-F | Evidence verification | Done | WS-F commit | 231 passed, 1 skipped |
| WS-G | Scoring | Done | WS-G commit | 248 passed, 1 skipped |
| WS-H | Gaps and selection | Done | WS-H commit | 268 passed, 1 skipped |
| WS-I | Legal and Regulatory Alignment Register | Done | d3886f7 | 282 passed, 1 skipped |
| WS-J | Clause library, policy builder | Done | WS-J commit | 291 passed, 1 skipped |
| WS-K | Implementation Roadmap | Done | WS-K commit | 297 passed, 1 skipped |
| WS-L | Review workflow | Done | WS-L commit | 302 passed, 1 skipped |
| WS-M | Six deliverables | Done (checkpoint approved with decisions) | WS-M commits | 320 passed, 1 skipped |
| ⏸ | **Checkpoint: owner reviews sample Testland deliverables** | | | |
| WS-N | LLM (Groq), fact check and budgets | Done | WS-N commit | 352 passed, 1 skipped |
| WS-O | Seed data and authenticity | Done | WS-O commit | 358 passed, 1 skipped |
| WS-P | UI/UX | Done | WS-P commit | 365 passed, 1 skipped |
| WS-Q | Security | Done | WS-Q commit | 380 passed, 1 skipped; ruff, bandit (-ll), pip-audit clean |
| WS-R | Tests and CI | Done | WS-R commit | 385 passed, 1 skipped (Postgres RLS); coverage core+services 88% |
| WS-S | Docs and deploy | Done | WS-S commit | 386 passed, 1 skipped; CI green incl. Docker image health check |
| Part 5 | Acceptance scenario | Done (local, 11 of 11 pass; Supabase re-run not done: no credentials) | Part 5 commit | 388 passed, 1 skipped |
| Part 6 | Checks, push, PR | Done — PR opened, not merged, not deployed | Part 5 commit | ruff, bandit, pip-audit clean; coverage 87.8% |

## Decisions
- Commits: author "Gopal Tomar" with the GitHub no-reply address (local git config); no AI attribution lines in commits or the PR.
- Spec handling (owner, 15 Dec 2026): the .docx originals, `docs/specs/confirmed_decisions.md` and `docs/specs/design_document.md` stay local and git-ignored; only `docs/specs/policy_toolkit_questions.md` and `docs/BUILD_BRIEF.md` are committed. The public explanation goes in `docs/METHODOLOGY.md` (WS-S), marked "pending Geospatial Programme review".
- The questionnaire Markdown is named `policy_toolkit_questions.md` (the brief's `policy_toolkit_questions_updated_4.md` name is superseded by the owner).
- Owner checkpoints after WS-E and WS-M; backup push of this branch after every green workstream; never push to `main`; ask before using real Supabase/Brevo/Groq credentials.

## Owner decisions — WS-E checkpoint (15 Dec 2026)
- Readings 1, 2, 4, 6, 7, 8 and 9 approved as recorded under Assumptions.
- Reading 3 changed: 3.4 ("more than one platform exists") counts only 2.2 systems with status Pilot, Operational for selected departments, Operational statewide or Operational but currently unavailable; Proposed and Under development do not count (`count(2.2.status in [...]) > 1`). Tested.
- Reading 5 changed: follow-on questions stay hidden when their trigger is "Do not know", but each is listed in the Data Request list as "to be asked once <trigger item> is answered" (chains included, e.g. 2.1 → 2.2 → 3.3/3.4). Implemented as `core.questionnaire.pending_follow_ons`; shown on the questionnaire page now and written to the Data Request list in WS-H. Tested.
- Reading 9 clarified: a blank "give …" box stays NULL and renders as [DATA REQUIRED] wherever the policy needs it (e.g. the agency name from 1.1). Never filled with generic text (WS-J).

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

- WS-E: questionnaire_v2.yaml is generated by scripts/build_questionnaire.py from docs/specs/policy_toolkit_questions.md (the committed Markdown of questionnaire v4). Printed text is copied verbatim; only the machine forms of the printed "Ask if" and follow-up prose are hand-written, each next to its printed text. A test re-reads the Markdown independently and compares all 50 items, and another checks that regeneration is byte-identical.
- WS-E "Ask if" readings (for owner review): "an agency or cell exists" (1.2, 1.3) = 1.1 is "An existing department informally performs nodal functions" or "Formally designated agency or cell exists"; "any platform is operational or in pilot" (3.3) = any 2.2 row with status Pilot, Operational for selected departments, Operational statewide or Operational but currently unavailable; "more than one platform exists" (3.4) = more than one row in the 2.2 register; "any application is operational" (6.3) = any 6.2 row with status Operational.
- WS-E: a dependent question appears only when its trigger is really answered; "Do not know", "Not applicable" or a disputed trigger hides it.
- WS-E: "Not applicable" is not offered on the gateway items 1.1, 1.4, 1.6, 2.1, 3.1, 4.1, 5.1, 6.1 (their options include the "none" answer) nor on 5.4, which has its own printed "Not applicable (explain)" option (explanation required).
- WS-E: options such as "None", "No dedicated resources", "No identified gaps", "No evaluation", "No improvement demonstrated" and "No expressly defined powers" cannot be combined with other options.
- WS-E: 1.9 ("Multiple choice, with priorities (text)") is treated as ranked, as the brief lists it with the ranked items; its priorities text is kept verbatim.
- WS-E: follow-up text boxes are optional and shown for the answers the printed "If ..." sentence covers; 5.4 "Not applicable (explain)" requires the text.
- WS-E: 4.2 headcounts accept whole numbers only; blank stays NULL (never estimated). Hidden table columns (e.g. 2.5 coverage when the dataset is not Available) are dropped, not stored.
- WS-E: evidence other than "Self-declared" needs a URL or an uploaded file; "Uploaded document" needs a file. New evidence is "Documented, unverified" (confidence M) or "Self-declared" (L), with review_by 12 months ahead. Uploads: 10 MB default, type by content (PDF, DOCX, XLSX, CSV, PNG, JPG), SHA-256 key assessment/<id>/<sha256>; signed URLs last 120 s.
- WS-E: until WS-F, respondents who disagree on an item are shown as "disputed" (no value, not scored); WS-F adds dispute records and resolution.
- WS-E: glossary tips link each item to the terms it uses (automatic match plus five paraphrased links: 1.1 Establishing instrument, 1.8 Data custodianship, 2.5 Data currency, 2.6 Authoritative data source, 3.2 Hybrid hosting).

- WS-F: verified confidence is H for Act, Rules, Gazette notification and Government Order; M for every other source type (official web page, Office Memorandum, Cabinet decision, official statement, uploaded document).
- WS-F: self-declared evidence has nothing to open, so it cannot be verified; the reviewer may return it asking for a document, or leave it self-declared (weight 0.4).
- WS-F: "returned" and "expired" are computed, not stored statuses: returned evidence (with the reviewer's note, who and when; migration 0003) and evidence past review_by weigh 0. Every accepted record gets review_by = 12 months; the reviewer can set another future date when verifying.
- WS-F: a reviewer cannot verify or return evidence they submitted.
- WS-F: when a respondent changes an answer, their verified evidence for that item/row returns to "Documented, unverified" (the verification was of the old answer); adding only explanatory text keeps it.
- WS-F: disputes are opened automatically when respondents disagree on an item or table row, close as "agreed" when the answers converge, and are resolved by a reviewer choosing the answer that stands (reason required). A resolution holds until any respondent changes their answer again. All answers are kept; disputed items are not scored and their evidence shows as Disputed.

- WS-G: rubric_v1.yaml copies the design document's ladders (worst → best) as exact option labels; the loader checks every ladder against the questionnaire. Where the design mapping attaches an evidence condition, it is applied as a gate: 1.2 "Binding directions" counts only with Act/Rules/Gazette/G.O. evidence ("legal basis cited"); 3.3 "Tested disaster recovery" counts only with dated evidence ("needs a test date"); 2.3 and 6.7 reach 4 only with Verified evidence, else 3 ("mandatory" / "published findings" have no structured answer); 3.7 scores 4 for CORS only with Verified evidence ("statewide coverage evidenced"). Gates apply to claimed and evidenced scores alike.
- WS-G: 3.7 "Other GNSS systems" scores 2 with the precision survey tools (the design mapping does not place it). 4.5 "No evaluation" scores 0 with "Attendance only". 5.4 "Not applicable (explain)" is excluded, not scored.
- WS-G: an item's evidence status is the best status among its evidence (returned evidence ignored); an answer with no usable evidence is self-declared (0.4). Expired-only evidence weighs 0.
- WS-G: coverage counts only items actually asked (follow-ons hidden by their "Ask if" are not counted); justified "Not applicable" is excluded from both sides; "Do not know", skipped and disputed lower coverage. A table item scores the mean of its scorable rows; a 2.5 row marked Available but missing coverage, digitisation or currency is not scored (unknown, not zero); 4.2 scores adequacy only.
- WS-G: the composite needs a value for all six dimensions; otherwise it is not shown. Tier: published when every dimension is published; "provisional" when coverage is met everywhere but evidence quality is not; else "insufficient evidence".
- WS-G: v1 pages built on the retired readiness flow were retired now rather than in WS-M (they could not run without it); see CHANGELOG.md. Migration 0004 drops the temporary legacy_v1_assessments table (0001 left unchanged).
- WS-P to do: the India map uses st.components.v1.html, deprecated in Streamlit 1.68 (replace with st.iframe).

- WS-H: gap_rules.yaml (39 rules, "pending Geospatial Programme review") follows the design document's "Gap raised" column. A gap is raised only where the answer shows an arrangement is absent (none / proposed / informal / under development, as listed per item); partial arrangements lower the score but raise no gap. Items with no gap rule are 1.4 (decides the package mode), 4.2 (staffing record; a missing headcount becomes a Data Request), the priority-ranking items and the registers.
- WS-H: gap status "identified" when the absence is backed by Documented or Verified evidence, else "reported_absence" (self-declared). "Do not know" → data_required (no severity, no decision asked); justified "Not applicable" → excluded. Disputed and skipped items raise nothing until resolved/answered.
- WS-H: severity is a design proposal: high when a linked requirement comes from a binding source (Appendix A binding = yes: GUIDE2021, DPDP2023, CERTIN2022 → R05, R06, R09, R10); medium when the answer is the bottom of the rubric ladder; low otherwise. Binding gaps are listed under "For legal review" with the exact sentence whether or not they are selected.
- WS-H: content/sources.yaml (Appendix A, checked_on 2026-12-08) and content/requirements.yaml (R01–R12, clause_ref null) were created now because the binding flag needs them; WS-I builds the legal register on them.
- WS-H: gap selections are stored per (gap code, table row) in gap_selections with a note; only a state_representative of that State may decide; each change is audited and invalidates every confirmed version of the assessment (services/workflow.invalidate). Scores are computed without any gap input (tested before/after selection).
- WS-H: Data Request list (services/data_requests.py) includes "Do not know" answers and rows, unanswered visible items, pending follow-ons ("to be asked once X is answered"), and 4.2 rows without a headcount. Each row names an institution type and an official source from gap_rules.yaml; never a named office. Answered items close their row.

- WS-I: the engine proposes a status per requirement from the questions that test it (hidden follow-ons and justified Not applicable are ignored): any unknown, disputed or undocumented question → Insufficient evidence; every question reported absent → Not addressed; all in place at the top of the rubric ladder with Documented/Verified evidence → Aligned, but only when an evidence excerpt quotes the State's text (otherwise Insufficient evidence, "State text not quoted"); anything else → Partially aligned. Unscored registers (2.2) count as in place when recorded with documentary evidence.
- WS-I: a reviewer confirms the proposal, or sets Aligned / Partially aligned with a reason (Aligned needs quoted State text), Conflicting (both texts quoted) or Not applicable (reason). Not addressed and Insufficient evidence are engine-only. When inputs later change the proposal, an earlier confirmation of an engine status is cleared and flagged for review again; reviewer-only statuses are kept. Each change is audited and invalidates confirmed versions.
- WS-I: "For legal review" = binding requirements (R05, R06, R09, R10) not confirmed Aligned or Not applicable, plus any Conflicting row. "Unresolved" = unconfirmed rows plus Conflicting and Insufficient evidence. The disclaimer is the design document's sentence. Sources older than 180 days (checked_on) are listed as a warning on the page; the export warning is wired in WS-M.
- WS-I: sources and requirements are upserted into their tables from the YAML on each register read (idempotent), so the alignment foreign key always resolves.

- WS-J: clause library in content/clauses/01–15 (52 clauses; "draft wording, pending Geospatial Programme review"). Wording is enabling policy language ("The State Government will …"); the institutional chapter says what a designating or constituting instrument "would need to set out" and refers order requirements to the roadmap. The loader runs the text guards on every template and checks every slot, item, source and requirement id; every gap rule's clause links back to its gap.
- WS-J: gap interventions are all optional: included only when the State selected the gap; not-selected and awaiting-decision gaps are excluded (awaiting ones listed as outstanding). Structural clauses (title, legal basis, principles, financing note, implementation, annexures) are always present; "strengthen" clauses appear when an arrangement already exists. Empty sections say why they are empty.
- WS-J: rendering by status — findings (one per included gap) carry a lead-in ("As reported by <department> on <date> (not yet documented), …" / "According to <document>, dated <date>, …"); a fact inside a provision carries the same attribution in brackets right after it; verified facts get a footnote (title, issuer, date, page/clause, URL or file SHA-256). National sources cited in clauses get footnotes from sources.yaml with their checked-on date. The department is the one recorded on the response, else the respondent's organisation from onboarding, else "the State respondent".
- WS-J: a blank "give …" detail renders as [DATA REQUIRED: <item> <slot> – <department> – <source>] and adds a Data Request row "Detail required for the policy: <slot>"; a disputed item renders [RESOLUTION REQUIRED: …]; an item answered "Do not know" puts a placeholder paragraph in its section. Financing never states amounts (no amount is collected).
- WS-J: answers now carry provenance (respondent, department, reported_at) without affecting equality, so scores and answer comparisons are unchanged. Definitions list the questionnaire glossary terms that appear in the draft. The draft text is checked by services/textguards.py (operative-order phrases and forbidden labels) before it is returned. The preview page is built in WS-L.

- WS-K: content/actions.yaml (38 actions) and content/kpis.yaml (one KPI definition per action, no target field — the loader rejects one). Actions enter the roadmap only from selected gaps; an action shared by several gaps (A-FIN-01) appears once. Default phases are a design proposal (foundations in Year 1, infrastructure and frameworks in Years 2–3, outcomes in Year 5); a dependency in the roadmap pushes an action to the dependency's year or later; dependencies whose gap is not selected are listed as "not in this roadmap", not assumed. The evidenced tier does not shift phases (tiers are often unpublished for lack of evidence); to confirm with the Geospatial Programme.
- WS-K: owners are institution types; for actions marked owner_from_item (1.1) the body is named only when the 1.1 detail is backed by Documented or Verified evidence. KPI baselines come only from Documented/Verified answers to the KPI's question (with attribution or the citation); self-declared, expired, disputed or unanswered → no baseline, with the reason. Seven actions carry "order or notification may be required" with the relevant authority type only (designation, coordination mechanism, authoritative sources, sharing framework, licence, posts, budget sanction).

- WS-L: confirmation stores an immutable snapshot of every input (answers with provenance, evidence metadata and effective status on the day, gaps with selections, reviewer legal decisions, content versions) and the SHA-256 of the content generated from that snapshot (policy paragraphs and notes, data requests, roadmap, scores, register, gap decisions; labels and dates excluded). Deliverables are rebuilt from the snapshot and must reproduce the stored hash. Confirming again creates a new version and supersedes the previous one.
- WS-L: invalidation — gap selection and legal status changes always invalidate (as specified); answer, register-row, dispute and evidence changes invalidate only when the regenerated content differs from the confirmed hash (so an identical re-save or a self-declared evidence note does not). The reason is stored and shown as a banner on the questionnaire and review pages; a telemetry event is logged.
- WS-L: confirmation needs the version.confirm permission (State representative of that State), the exact checkbox statement, no gap awaiting a decision and no open dispute. [DATA REQUIRED] placeholders do not block confirmation: they stay visible in the FINAL DRAFT and the Data Request list. Re-confirming unchanged content is refused.
- WS-L: "recompute only affected outputs" — the engines are deterministic and fast, so the whole draft is regenerated; the item → gap → clause → action (+ requirement, KPI) dependency map is used to explain what each change affects in the change summary, which also lists paragraphs, actions, scores, register rows and gap decisions that changed since the latest confirmed version.
- WS-L: tabs cannot be switched programmatically in Streamlit, so "go to the question" from the preview opens the questionnaire with a banner naming the question and its dimension tab.
- WS-M: the six deliverables are built in memory from a package (latest valid confirmed version → "FINAL DRAFT — not an approved policy", or the live preview → "DRAFT FOR REVIEW"): Assessment Report (DOCX, PDF), Draft Policy (DOCX with Word heading styles and real footnotes, PDF with numbered notes, MD with [^n] footnotes; placeholders shaded), Legal Register, Data and Institutional Register, Roadmap and Evidence and Consultation Annex (XLSX + PDF each). Plus package.json and a ZIP with MANIFEST.txt (SHA-256 and size per file, app/questionnaire/rubric/gap-rule/clause/action versions, content hash, generation time). Only the hash and metadata of a download are stored (exports table) with the deliverable_exported event.
- WS-M: python-docx has no footnote API; a footnotes part (separators -1/0 plus one note per reference) is added to the package. Standard PDF fonts are WinAnsi, so → ≥ ≤ ₹ are written as -> >= <= Rs. in PDFs only.
- WS-M: determinism — generation time is injected; DOCX/XLSX zip entries and the package ZIP use that time; reportlab runs in invariant mode. Same inputs and time give byte-identical files (tested).
- WS-M: every XLSX sheet must have exactly one status, confidence and source_id column (the writer refuses otherwise); a questionnaire column that clashes (3.6 "status") is shown as answer_status. Status values are the evidence statuses (verified, documented_unverified, self_declared, disputed, expired, null, not_applicable); confidence H/M only for evidenced rows, L for self-declared; source_id = evidence ids (EV-n), requirement source id, or the question/clause for generated rows.
- WS-M: the header note "DRAFT – contains unverified items" is shown while any provision/finding rests on unverified answers or a placeholder remains, even on a FINAL DRAFT; it is also listed as a package warning. Sources checked more than 180 days ago are listed in the Legal Register note and the package warnings.
- WS-M: every deliverable's full text passes services/textguards.py before any file is produced; a failure stops the whole package.
- WS-M fixes found while reviewing the samples: five gap-rule data-request sources containing commas were being split by YAML (now quoted, and the loader rejects any data_request that is not exactly department + source); 3.2 now reads "main barriers … in the order given by the State" (1.9 asks for barriers, not priorities); objectives are rendered as (a)…(n) list items.
- WS-M (fix to WS-F logic, found by an intermittent test): a reviewer's dispute resolution was held valid while no answer had a later timestamp than the resolution; on a coarse clock (Windows, about 15 ms) a change saved in the same tick was missed. Migration 0005 adds disputes.resolution_fingerprint (SHA-256 of each disputed answer's id, state and value at resolution); the resolution holds exactly while that is unchanged. Older resolutions without a fingerprint keep the timestamp rule. A frozen-clock test covers it.
- WS-M: scripts/sample_testland.py builds a fictional Testland package (preview with an open dispute, then confirmed version 1) on a throw-away database into the git-ignored local_samples/ folder.
- WS-N: services/llm.py (replaces core/llm.py) — server-side key only; Groq client with max_retries=0 so our own retries are counted: 2 retries on 429/5xx, honouring retry-after (capped at 20 s), otherwise 2 s/4 s backoff; 30 s timeout; GROQ_FALLBACK_MODEL tried after the main model fails. Checked against the Groq reasoning docs (read 15 Dec 2026): gpt-oss-120b accepts reasoning_effort low/medium/high only and does not support reasoning_format, so requests use reasoning_effort="low", include_reasoning=false, temperature 0.5 (recommended 0.5–0.7), max_completion_tokens 1500, JSON object mode for polishing.
- WS-N: budgets — every Groq attempt (including failed ones) is a counted llm_calls row; the global daily cap (LLM_DAILY_REQUEST_BUDGET, UTC day), per-user daily cap and requests-per-minute throttle are checked before each attempt; cache hits, refusals and over-budget refusals are logged uncounted. Token cap: estimated input (3.5 characters per token) + 1500 completion tokens must be ≤ LLM_MAX_REQUEST_TOKENS (new optional key, default 6000). llm_cache stores accepted outputs only, keyed by SHA-256 of prompt version, model, purpose and full prompt. llm_calls holds no prompt or answer text (rejection reasons name the kind of problem).
- WS-N: polishing is per section, on request, for "provision" paragraphs only (findings quote evidence; definitions, objectives and placeholders are not sent). Each polished paragraph is fact-checked against its own template wording (services/factcheck.py: numbers, URLs, month names, legal/clause words, capitalised multi-word names, locked tokens — placeholders, “quoted” answers and “(according to / as reported by …)” attributions — plus the operative-phrase guard). The stricter source (the paragraph itself, not the whole evidence store) was chosen so that the AI cannot move a fact into a paragraph that did not cite it. A rejected suggestion is logged and the template stays.
- WS-N: accepted wording is stored in polished_sections (migration 0006) with the hash of the section's template wording; it is applied only while that hash holds, so any input change falls back to template text automatically. Accepted polish is part of the confirmation snapshot (versions reproduce exactly); accepting or reverting re-checks any confirmation. The annex's paragraph-source map and package.json mark polished paragraphs.
- WS-N: Copilot (services/copilot.py) — no passage above the relevance floor → exactly "Data not available in the framework." (no AI call). The AI sees numbered passages [P1]…; an answer is accepted only if it is exactly that sentence or cites at least one supplied passage, cites no other, and passes the fact check against the passages. Otherwise, or with AI off/over budget, the passages are shown as excerpts with a notice. The in-app document uploader was removed (the Cloud disk is not permanent); maintainers add documents to data/framework/ in the repository. Telemetry: copilot_query (hit count and mode only) and llm_polish (result and section only).
- WS-N: no real Groq key was used; all tests use a fake client. The privacy notice now says what is sent to Groq.
- WS-O: seed CSVs kept with their NULL discipline. Four columns in state_reference.csv held hand-assigned values with no documented official source (major_industries; tourism, startup-ecosystem and digital-governance "High/Medium/Low" ratings, set in build_dataset.py). Giving them a source id would invent provenance, so they are now NULL for all 36 rows (and build_dataset.py emits NULL); the data dictionary says "Not yet sourced", SRC09 is marked not filled, and data/methodology.md is updated. The State Explorer shows them as not available. **Owner may override** by supplying a documented source and method. dominant_economic_sectors is attributed to SRC15 (it is computed by the framework's recommendation logic) and population_density to SRC01 (derived from Census population and area).
- WS-O: tests/test_data_authenticity.py now checks: every catalogued source has an id, authority, dataset and an https official URL (SRC15, the framework itself, is internal); every non-empty seed column maps to a catalogued source id (identifier, year, citation and confidence columns are exempt as metadata); the removed ratings stay NULL; the dictionary covers every column; all 15 Appendix A reference sources have an https URL and checked_on; every requirement cites a known source and every clause aligns only with known requirements. Appendix A sources were already in content/sources.yaml and are seeded into the sources table (WS-I).
- WS-P: sidebar as in the brief — Home · My assessments · the five-step stepper (Assess → Gaps and selection → Preview → Confirm → Downloads) · Legal register · Implementation roadmap · Registers · Evidence queue (reviewers) · Policy Copilot · State context · India map · Best practices · Glossary · Privacy notice · Administration (admins). The Implementation roadmap is kept in the list although the brief's list omits it (the page exists and is a deliverable; assumption). Each stepper button carries its status in words and a symbol ("◐ 1. Assess — 4 of 10 answered"); the Preview/Confirm/Downloads steps open the matching stage of Review and confirm. Stepper status comes from workflow.progress() (inputs and versions only, no policy build) so it is cheap on every page.
- WS-P: new pages My assessments (progress, gap decisions, disputes, confirmation chip, evidence by dimension, shortcuts) and Registers (deliverable 4 on screen). Evidence meter per dimension on the questionnaire page. Status chips (ui/components.py) always show text plus a symbol; colour pairs meet WCAG AA 4.5:1 (tested). Empty states for no assessments and empty registers.
- WS-P: escaping — every value interpolated into unsafe_allow_html is escaped (core/toolkit.py helpers, chips); user text shown through Markdown (evidence titles, issuers, excerpts, URLs, register system names) uses the Markdown escaper. The India map uses st.iframe (st.components.v1.html is deprecated in Streamlit 1.68); its HTML is built only from repository data.
- WS-P: fixed a pre-existing crash: the roadmap page raised PermissionDenied for roles without preview.view (administrators); it now shows an explanation, like the other pages.
- WS-Q: authorisation — a test parses every public service function that takes `actor` and fails unless it calls `authz.require` (directly or through a helper it hands the actor to); the few exemptions are listed with reasons (telemetry, post-change recheck, AI availability). Runtime tests: anonymous, pending and other-State actors are refused on every scoped read and write. Two gaps found and closed: recording a download (`deliverables.record_download`) and spending AI budget (`llm.complete`) now check permissions.
- WS-Q: secrets — `core/logsafe.py` redacts configured secret values and secret-shaped strings (JWTs, Groq/Supabase/Brevo keys, passwords in connection URLs) from every log record and traceback; in production an unexpected page error shows only a short reference, details go to the redacted log; `.streamlit/config.toml` sets `showErrorDetails = "none"` and `maxUploadSize = 10`. Pages show `str(exc)` only for the app's own exception types (tested). The service-role key is never referenced in UI code (tested). No string-built SQL (tested).
- WS-Q: pinned `requirements.txt` (runtime) and `requirements-dev.txt` (pytest, pytest-cov, ruff, bandit, pip-audit); `streamlit-folium` removed (no longer used). `ruff.toml` added; style-only rules are not adopted and are listed in the file. Every broad `except Exception` is either narrowed or documented with a reason and logged. Bandit fixes: MD5 for the corpus signature marked `usedforsecurity=False`; the GeoJSON fallback download is restricted to its fixed https URL.
- WS-Q: test fixture `people` moved to tests/conftest.py (ruff removed the "unused" import that tests relied on).
- WS-R: golden Testland package — tests/golden/testland_{final,preview}.txt hold the canonical text of every file of the reproducible sample (DOCX paragraphs, tables and footnotes; XLSX cells; Markdown; package.json; manifest file list; PDF page counts). Text rather than bytes is compared so the test does not depend on the platform's zlib; byte-for-byte reproducibility is tested separately. To accept an intended change: UPDATE_GOLDEN=1, review the diff, commit. The sample now runs on an injected ticking clock (`core.models.set_clock`, used only by the sample) and fixed register row keys; two runs give byte-identical ZIPs.
- WS-R: fixed a latent non-determinism: responses were ordered by `updated_at` only, so two answers saved within the same clock tick (≈15 ms on Windows) could swap order; now ordered by `updated_at, id`.
- WS-R: scripts/smoke_app.py (AppTest) renders all 16 pages for all five roles with the development bypass on a throw-away database, and follows the stepper to the Downloads stage; tests/test_smoke_app.py runs it.
- WS-R: the India map's CartoDB Light/Dark base layers were removed — CartoDB tiles now require an API key (zero-cost rule). Street (OpenStreetMap), Satellite and Terrain (Esri, attribution shown) remain.
- WS-R: .github/workflows/ci.yml (ruff, bandit -ll, pip-audit, pytest with coverage ≥ 80% on core/ and services/; no secrets; read-only token) and keepalive.yml (SELECT 1 every second day via the SUPABASE_DB_URL repository secret; prints only "ok"; warns and skips when the secret is absent). Actions pinned to commit SHAs (checkout v7, setup-python v7). Note: GitHub disables scheduled workflows after 60 days without repository activity; the admin guide will say how to re-enable it.
- WS-S: README rewritten for v2; docs/USER_GUIDE.md, docs/ADMIN_GUIDE.md, docs/DEPLOYMENT.md (click-by-click Supabase, Brevo, Groq, Streamlit Community Cloud, GitHub secret, first admin, weekly backup; secrets checklist; free-tier limits and their effects), docs/METHODOLOGY.md (marked "pending Geospatial Programme review"), CHANGELOG. Dashboard labels in DEPLOYMENT.md were written from knowledge as of December 2026 and could not be checked against live dashboards (no accounts used); the guide says so.
- WS-S: Supabase must send a **6-digit** code (the app accepts exactly 6 digits): DEPLOYMENT.md says to set Email OTP Length = 6 and to put `{{ .Token }}` in the Magic Link and Confirm signup templates.
- WS-S: the Postgres engine disables server-side prepared statements (`prepare_threshold=None`), so either Supabase pooler mode works.
- WS-S: dates in services now come from `core.models.utctoday()` (UTC, follows the injected clock) instead of the server's local date; the golden package no longer depends on the day it runs (CI in UTC had failed against references generated in IST). Instrument dates up to one day ahead are accepted, because "today" in India can be tomorrow in UTC until 05:30 IST. The sample uses one fixed instant for every timestamp, so the golden text does not depend on how often the code reads the clock.
- WS-S: Docker image not built locally (Docker Desktop not running); the CI `docker` job builds it and waits for the health check — passed on GitHub Actions.
- Final check before the PR: the Best practices page did not yet carry the "summary — source not yet verified" label recorded as an assumption above. Fixed: international summaries are labelled on the page and in the Copilot's passage titles; the two Appendix A Indian precedents (Delhi GSDI Act 2011, AP G.O. Ms. No. 6 of 2026) are listed with their official URLs; the page states it is reference only and never a State's own evidence (tested).

## Owner decisions at the WS-M checkpoint (15 Dec 2026)
1. A confirmed version shows both "FINAL DRAFT — not an approved policy" and "DRAFT – contains unverified items" while any statement rests on unverified answers or a [DATA REQUIRED] box remains.
2. No evidenced composite or tier unless every dimension passes the thresholds; never fall back to the claimed score. The evidenced score is shown for each dimension that passes both thresholds (status "published"); every other dimension is marked "insufficient evidence" (report, app, package.json, change summary). Implemented as DimensionScore.evidenced_shown and ScoreReport.evidenced_composite_shown; the content hash still uses the raw values, so display rules do not affect confirmation.
3. Deliverables attribute answers to departments, never personal names. The revision history reads "Confirmed by State representative, <department>, on <date>"; role and department are stored in the immutable version snapshot at confirmation (department, else organisation, else "[department not recorded]"). Names stay only in the internal audit log visible to admins. package.json carries no user identifiers (respondent_id, confirmed_by, resolved_by etc. removed; the user→organisation map is exported as a list of organisations).
4. Wherever a claimed score appears (Assessment Report, app, exports, change summary, home page) it is labelled "Claimed score — based on reported answers, not yet evidenced" (scoring.CLAIMED_LABEL). tests/test_score_labels.py checks the report, package.json, revision history and scans app/service strings for unlabelled claimed scores.

## Open questions
- Privacy notice: contact address for deletion requests, retention period confirmation, and data-location requirements (Takshashila to provide).
- International best-practice cases: provide sources or remove?
- Rubric ladders and the 70% / 0.6 thresholds (Appendix B) — Geospatial Programme to confirm.
- Privacy notice text — Takshashila to review before launch.
- Groq organisation limits — confirm on the limits page.

## Future features (not part of v2)
- **State Benchmarking (evidenced scores only)** — compare States/UTs on evidenced, published-tier scores only.

## Acceptance results (Part 5)

Run on 16 Dec 2026 with `scripts/acceptance_local.py` (APP_ENV=local, throw-away SQLite,
local storage, fictional Testland users; AI steps with a fake Groq client, no network). Also
run in CI by `tests/test_acceptance.py`. UI rendering of every page for every role is
covered by `scripts/smoke_app.py`.

| Step | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | Admin signs in, approves a State representative and a reviewer for TL | PASS | ADMIN_EMAILS user is an approved administrator; session and login recorded; representative and reviewer approved with TL scope |
| 2 | Representative onboarding (Drafting State policy) | PASS | onboarding_submitted, access_approved, login events; purpose recorded; IP stored as 203.0.113.0 (last octet zeroed); NULL IP and user-agent outside a browser request |
| 3 | Answer every item with a mix | PASS | all 49 visible items answered (1 hidden by its condition); answered, Do not know and justified Not applicable present; uploaded fictional PDF, documented URL and self-declared answers |
| 4 | Reviewer verifies two records; one dispute | PASS | 2 verified; representative refused as verifier; one open dispute on 3.5 |
| 5 | Select gaps; deselect one optional and one binding gap | PASS | 23 decisions; claimed/evidenced scores, coverage, quality and tier identical before and after; deselected binding gap stays "For legal review" |
| 6 | Preview: citations, placeholders, For legal review, back-links | PASS | every paragraph stating State facts or placeholders links to its question ids; fixed framing paragraphs cite only curated national sources; footnotes and `[DATA REQUIRED …]` present; DRAFT FOR REVIEW label |
| 7 | Change an answer, change summary, confirm | PASS | dispute resolved; change summary lists 1.6 and the affected clauses, gaps, actions, KPIs, requirements; confirmed as version 2; analyst refused |
| 8 | Six deliverables, package.json, ZIP | PASS | every DOCX/XLSX/PDF/MD opens; label in each; real Word footnotes; placeholders kept; all KPI targets blank; status/confidence/source_id columns; ZIP checksums verified for 14 files; order-phrase and label scan clean |
| 9 | Edit an answer: invalidation and banner | PASS | version 2 invalidated ("Answer changed (1.6)"); banner shown |
| 10 | Admin dashboard | PASS | TL events listed; CSV export; database and storage usage reported; backup ZIP with tables and storage manifest; last backup recorded |
| 11 | AI off / bad AI answer / budget 0 | PASS | full 15-section draft from templates with AI off; invented numbers rejected by the fact check and logged without text; budget 0 → "AI polishing unavailable today — template text used" |

**Supabase re-run of steps 1–3 and 8: not run.** No credentials were used, as agreed
(ask before any real Supabase, Brevo or Groq credentials). To do after the owner sets up
the project (docs/DEPLOYMENT.md).

Found while building the acceptance run: `config.get_settings()` is cached for the
process, so changed secrets take effect after an app reboot (as DEPLOYMENT.md says).

## Part 6 checks (16 Dec 2026)
- `.gitignore` covers `.env`, `.streamlit/secrets.toml`, `*.db`, `uploads/`, `storage/`,
  `backups/`, `.venv/`, `__pycache__/`, coverage files, `local_samples/`, the local spec
  files (checked with `git check-ignore`); no secret or data file is tracked.
- Tracked files scanned for email addresses and key-shaped strings: only deliberate fakes
  on example.org / example.com in tests.
- `ruff check .` clean; `bandit -ll` no medium/high issues; `pip-audit -r requirements.txt`
  no known vulnerabilities; `pytest` 388 passed, 1 skipped (Postgres RLS, needs
  TEST_DATABASE_URL); coverage of core + services 87.8%.
- CI green on GitHub Actions (checks and Docker image health check).
- All commits authored by Gopal Tomar (no-reply address); no AI attribution lines.
