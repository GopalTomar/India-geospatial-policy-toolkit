# Methodology — scoring, evidence rules and limits

> **Status: pending Geospatial Programme review.** The rubric ladders, weights, thresholds,
> tiers, gap rules and clause wording described here are design proposals of the toolkit
> team. They are not sourced standards and have not yet been reviewed by Takshashila's
> Geospatial Programme. Every score and document records the rubric and questionnaire
> versions that produced it (`rubric_v1`, questionnaire `v4-2026-12`).

## 1. Principles

1. **Nothing is invented.** Facts, numbers, names, dates, links and legal status come only
   from the State's answers and evidence, or from the curated source list. Unknown values
   stay empty (NULL) and appear as `[DATA REQUIRED: …]`, never as generic text or zero.
2. **Evidence decides how a statement is made**, not whether the State's answer is shown.
3. **Choosing which gaps to address never changes a score.** Scores are computed from
   answers and evidence only; gap selection is not an input (tested).
4. **The output is a draft.** It contains no Government Order text and is never labelled
   approved: *DRAFT FOR REVIEW* before confirmation, *FINAL DRAFT — not an approved policy*
   after it.
5. **The toolkit works fully without AI.** AI may only reword text, under a fact check.

## 2. Inputs

**Questionnaire v4:** up to 50 items in six dimensions — (1) Institutional framework and
governance, (2) Geospatial data infrastructure and standards, (3) Technology and digital
platforms, (4) Human resources and capacity development, (5) Legal and regulatory,
(6) Applications, public service delivery and impact. Some items are asked only when an
earlier answer makes them relevant. If the trigger was answered "Do not know", the
follow-on is not asked; it is listed in the Data Request list as "to be asked once
<trigger> is answered".

**Answer states:** *Answered*; *Do not know* (excluded from scoring, creates a data
request); *Not applicable* with a required justification (excluded from scoring);
*Skipped* (not yet answered). If two respondents of the same State give different answers,
the item is **Disputed** and excluded until a reviewer resolves it; answers are never
overwritten.

**Evidence** (per answer): type, title as printed, issuer, date, URL, page/clause, excerpt
(≤ 300 characters) and optionally a private file. Status and weight:

| Status | Rule | Weight in evidence quality |
|---|---|---|
| Verified | a reviewer checked it against the source (not their own submission); confidence H for Act, Rules, Gazette notification or Government Order, M for other sources | 1.0 |
| Documented, unverified | cited by the respondent, not yet reviewed | 0.75 |
| Self-declared | an answer with no usable evidence | 0.4 |
| Disputed, expired (review date passed, default 12 months), returned | not usable | 0 |

An item's evidence status is the best status among its usable evidence.

## 3. Item scores (0–4)

Each scored item follows one rule in `content/rubric_v1.yaml`:
- **ordinal** — options ranked worst → best; score = 4 × position / (number of options − 1).
- **count** — options ticked ÷ options counted × 4; a "none" option scores 0.
- **highest** — the score of the best option ticked.
- **table** — the mean of row scores; rows answered "Do not know" are excluded, and a row
  with an unknown component is unknown, not zero.
- **not scored** — ranked items and items 2.2, 3.2, 6.3 (descriptive).

**Gates:** some options count only with a particular kind of evidence — a primary legal
instrument (Act, Rules, Gazette notification, Government Order), dated evidence, or (for
the top score of certain items) Verified evidence; otherwise the score is capped.

Item 3.4 counts only systems in the 2.2 register whose status is *Pilot*, *Operational for
selected departments*, *Operational statewide* or *Operational but currently unavailable*.
Proposed and under-development systems do not count.

## 4. Dimension scores, coverage and evidence quality

For each dimension, over the items that apply (excluded items are left out):
- **Coverage** = items scored ÷ items that apply.
- **Evidence quality** = the mean evidence weight of the scored items.
- **Claimed score** (0–100) = mean item score × 25, counting every answer as reported.
  It is always labelled *"Claimed score — based on reported answers, not yet evidenced"*
  and must not be quoted as the State's readiness score.
- **Evidenced score** (0–100) = mean item score × 25 over items with Verified or Documented
  evidence only.

A dimension **passes** when coverage ≥ 0.70 and evidence quality ≥ 0.60. Its evidenced
score is shown only if it passes; otherwise it reads *"insufficient evidence"* (coverage
below threshold) or is marked provisional (quality below threshold).

## 5. Composite and tier

Dimensions are weighted equally. The **evidenced composite** and the **tier** are published
only when **every** dimension passes; there is no fallback to the claimed score. Tiers on
the evidenced composite: *Emerging* (0–39), *Developing* (40–69), *Advanced* (70–100).
Otherwise the report shows "provisional" or "insufficient evidence".

## 6. Gaps and data requests

Each item has a rule in `content/gap_rules.yaml`: which answers indicate absence, the gap
code (G<item>), severity, implications, and the clause and actions that would address it.
A gap is *identified* (from evidenced answers), *reported absence* (self-declared),
*data required* (unknown: a data request names the department and source to ask) or
*excluded*. Gaps linked to a binding requirement are flagged "For legal review" with the
sentence: "Choosing not to address this gap does not remove the obligation or establish
compliance."

## 7. Legal and Regulatory Alignment Register

Requirements R01–R12 (`content/requirements.yaml`) are paraphrased from the curated
sources (`content/sources.yaml`, checked 8 December 2026); clause numbers stay empty until
a person reads the primary text. For each requirement the engine **proposes** a status from
the questions that test it: *Aligned* (all covered, with the State's text quoted),
*Partially aligned*, *Not addressed* (absence reported), or *Insufficient evidence*
(unknown, undocumented or not quoted). Only a reviewer can record *Conflicting* (with both
texts) or *Not applicable* (with a reason). There is **no percentage**: one conflicting
requirement matters more than several aligned ones. Sources older than 180 days show a
staleness warning.

## 8. Draft policy

Fifteen sections are assembled from a clause library (`content/clauses/`) written in
enabling, non-operative language. Each paragraph carries the question ids it depends on,
and its wording follows the evidence:

| Evidence | Wording |
|---|---|
| Verified | the fact, with a footnote to the source |
| Documented, unverified | "According to <document> …" |
| Self-declared | "As reported by the State …" |
| Disputed | `[RESOLUTION REQUIRED: …]` |
| Unknown | `[DATA REQUIRED: item – department – source]` |

Only gaps the State chose to address produce provisions. A text guard rejects operative
order phrases (for example "is hereby constituted"). Deliverables attribute answers to
departments, never to named individuals.

## 9. Implementation roadmap

Actions come only from selected gaps (`content/actions.yaml`), placed in years 1, 2, 3 and
5 without preceding their dependencies. Owners are institution types unless evidence names
the body. KPI baselines come from evidence or stay empty; **targets are always blank** for
the State to set. Where an order or notification may be needed, the roadmap says so and
names only the type of authority.

## 10. Optional AI (Groq `openai/gpt-oss-120b`)

- **Polishing** rewrites one section's provisions on request. The output is rejected
  unless it passes the fact check: no new numbers, dates, URLs, capitalised names, legal or
  clause references; placeholders and quotations unchanged; no operative phrases; not more
  than twice as long. The State representative must accept it; any later change to the
  section's inputs reverts it to the template.
- **Policy Copilot** answers only from retrieved framework passages, citing them, or says
  exactly "Data not available in the framework."
- Daily, per-user and per-minute budgets; nothing personal or confidential is sent beyond
  the section text or question; prompts and outputs are not stored in usage logs.

## 11. Reference data (State context, map)

Seed data follow the rules in `data/methodology.md`: every value has a source id; unknown
values are NULL. Four hand-assigned ratings in earlier versions (major industries, tourism,
start-up ecosystem and digital governance maturity) were removed in v2 because they had no
documented source; they stay empty until filled from a documented official source.

## 12. Limits

- The rubric, thresholds, tiers and gap rules are unreviewed proposals (see status above).
- Scores measure what the State reported and evidenced in this questionnaire, not the
  quality of implementation on the ground.
- Verification checks that a document says what is claimed; it is not a legal opinion.
- The legal register paraphrases sources; it does not reproduce or interpret clause text.
- Comparing States is out of scope for v2. A future *State Benchmarking* feature would use
  evidenced scores only.

**Open items (not yet verified; never hard-coded as fact):** NGP 2022 clause numbers and
its fundamental data themes with lead agencies; DST's list of sensitive attributes under
the 2021 Guidelines; DPDP Rules phase dates beyond Phase I; MeitY cloud empanelment and
data-location rules (item 3.2); NDMA guidance on GIS for disaster risk (item 6.6); the
rubric ladders and thresholds; the privacy notice text; Groq free-plan limits for the
organisation.
