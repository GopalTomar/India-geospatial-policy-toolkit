"""Readiness Assessment Tool: 6 dimensions x 4 questions. Scores are real submissions."""
import streamlit as st

import config
from core import data_loader, db, framework_content, toolkit
from services import scoring, classifier

_OPTS = {0: "0 — Not started", 1: "1 — Initial", 2: "2 — Partial",
         3: "3 — Substantial", 4: "4 — Mature"}


def render():
    toolkit.tool_intro(
        "Readiness Assessment Tool",
        "Score a State/UT's geospatial readiness across 6 dimensions (24 questions) "
        "and classify it into a capacity tier. A score exists only after you submit — "
        "no State/UT ships pre-scored.",
        "State/UT + your answers to 24 readiness questions + your name for attribution.",
        "A composite readiness score, capacity tier, dimension breakdown and gaps.",
        step="readiness")

    name = toolkit.require_state()
    if not name:
        return
    row = data_loader.get_state(name)
    code = row["state_code"]

    existing = db.latest_assessment(code)
    if existing:
        st.info(f"Latest submission for {name}: **{existing['tier']}** "
                f"({existing['composite_score']}/100) by {existing['created_by']} "
                f"on {existing['created_at'][:10]}. Submitting again creates a new record.")

    responses = {}
    incomplete = []
    st.caption("Rate each item on a 0–4 scale: "
               "**0** Not started · **1** Initial · **2** Partial · "
               "**3** Substantial · **4** Mature. Every item starts unanswered — "
               "set each one honestly so the score reflects this State/UT, not a default.")
    with st.form("readiness"):
        for dim in config.READINESS_DIMENSIONS:
            st.subheader(dim)
            answers = []
            for i, q in enumerate(framework_content.READINESS_QUESTIONS[dim]):
                val = st.radio(q, options=[0, 1, 2, 3, 4], index=None, horizontal=True,
                               format_func=lambda x: _OPTS[x], key=f"{code}-{dim}-{i}")
                answers.append(val)
            if any(a is None for a in answers):
                incomplete.append(dim)
            responses[dim] = answers
        who = st.text_input("Your name / role (required for attribution)")
        submitted = st.form_submit_button("Calculate readiness", type="primary")

    if submitted:
        answered = sum(1 for ans in responses.values() for a in ans if a is not None)
        if incomplete:
            st.error(f"Please answer all 24 questions before scoring — {answered}/24 "
                     f"answered. Unanswered dimensions: {', '.join(incomplete)}.")
            return
        if not who.strip():
            st.error("Please enter your name/role — submissions must be attributable.")
            return
        composite, dim_scores = scoring.score_assessment(responses)
        tier = classifier.classify_tier(composite)
        ts = db.save_assessment(code, name, composite, tier, dim_scores, responses, who.strip())
        st.success(f"**{tier}** — composite **{composite}/100** "
                   f"(by {who.strip()} on {ts[:10]}).")
        _results(composite, tier, dim_scores)
        _strengths_gaps(dim_scores)
        st.caption("⚠ This is a **self-assessment**, not an independent audit or an "
                   "official rating. It reflects your inputs on this date and should be "
                   "validated with the relevant departments before use in decisions.")

    # Show the latest result + next action whenever one exists.
    latest = db.latest_assessment(code)
    if latest:
        st.divider()
        toolkit.next_action(
            f"Review {name}'s gaps, or generate an implementation roadmap for the "
            f"'{latest['tier']}' tier.",
            "gap_analysis", "Go to Gap Analysis")
        if st.button("Or: generate the roadmap now", key="ra_to_roadmap"):
            toolkit.nav_to("roadmap_generator")


def _results(composite, tier, dim_scores):
    from core import charts
    c1, c2 = st.columns([1, 1.3])
    try:
        c1.plotly_chart(charts.score_gauge(composite, tier), use_container_width=True)
        c2.plotly_chart(charts.readiness_radar(dim_scores), use_container_width=True)
        st.plotly_chart(charts.dimension_barh(dim_scores), use_container_width=True)
    except Exception:
        c1.metric("Composite", f"{composite}/100")
        c2.write(f"Tier: {tier}")
        st.bar_chart(dim_scores)


def _strengths_gaps(dim_scores):
    strengths = [d for d, s in dim_scores.items() if s >= 70]
    gaps = [d for d, s in dim_scores.items() if s < 50]
    c1, c2 = st.columns(2)
    c1.markdown("**Strengths (≥70):** " + (", ".join(strengths) or "—"))
    c2.markdown("**Priority gaps (<50):** " + (", ".join(gaps) or "—"))
