"""Toolkit Home — action-oriented landing page ('What do you want to do today?')."""
import streamlit as st

from core import toolkit, data_loader


def render():
    st.title("State Geospatial Policy Toolkit")
    st.markdown(
        "<div class='tk-intro'>A practical toolkit that walks you through building a "
        "State/UT geospatial policy — from context and readiness diagnosis to gaps, "
        "planning, a drafted policy, compliance, benchmarking and a complete exported "
        "package. Grounded in your framework; honest about missing data.</div>",
        unsafe_allow_html=True)

    # Quick state picker + the headline action.
    c1, c2 = st.columns([2, 1])
    names = data_loader.state_names()
    cur = toolkit.active_state()
    idx = names.index(cur) if cur in names else 0
    chosen = c1.selectbox("Working State/UT", names, index=idx,
                          help="Sets the context for every tool.")
    toolkit.set_active_state(chosen)
    c2.markdown("<br>", unsafe_allow_html=True)
    if c2.button("▶️ Start Toolkit Workflow", type="primary", use_container_width=True):
        toolkit.nav_to("workflow")

    st.subheader("What do you want to do today?")

    cards = [
        ("🧭 Build State Policy Context",
         "Review a State/UT's geography, economy, hazards and framework-derived focus areas.",
         "A selected State/UT.",
         "A context summary that seeds every other tool.",
         "Open State Context Builder", "state_explorer"),
        ("📋 Assess State Readiness",
         "Score geospatial readiness across 6 dimensions (24 questions) and get a capacity tier.",
         "Your responses to 24 readiness questions.",
         "A readiness score, tier, dimension breakdown and gaps.",
         "Open Readiness Assessment", "readiness"),
        ("🧩 Review Gaps",
         "Synthesise institutional, data, technology, capacity, legal and implementation gaps.",
         "A completed readiness assessment (and optional compliance check).",
         "A categorised gap summary derived from your own inputs.",
         "Open Gap Analysis", "gap_analysis"),
        ("🛣️ Generate Implementation Roadmap",
         "Produce a phased Year 1/2/3/5 plan with KPIs based on the capacity tier.",
         "A readiness tier (auto-used if assessed).",
         "A 3-year and 5-year roadmap with KPIs.",
         "Open Roadmap Generator", "roadmap_generator"),
        ("📝 Generate Draft Policy",
         "Assemble an 11-section model State Geospatial Policy (no invented facts).",
         "State/UT, tier and priorities.",
         "A structured, editable policy draft.",
         "Open Policy Drafting Tool", "policy_generator"),
        ("⚖️ Check Legal Compliance",
         "Self-assess against the framework's 5 legal/regulatory components.",
         "Which legal components are in place.",
         "A compliance score, checklist and priority gaps.",
         "Open Legal Compliance Checker", "legal_compliance"),
        ("📊 Compare Assessed States",
         "Benchmark only States/UTs that have a completed assessment (no fabricated scores).",
         "Two or more completed assessments.",
         "A like-for-like comparison of readiness.",
         "Open State Benchmarking Tool", "comparison"),
        ("📦 Export Policy Package",
         "Bundle context, readiness, gaps, draft, compliance, roadmap and references.",
         "Whatever you have completed so far.",
         "A complete package as Markdown / DOCX / PDF.",
         "Open Policy Package Exporter", "exporter"),
        ("🤖 Ask the Framework Copilot",
         "Ask questions answered strictly from your framework documents.",
         "A question (and optionally an uploaded framework PDF).",
         "A grounded answer with cited source excerpts.",
         "Open Framework Q&A", "copilot"),
    ]

    cols = st.columns(3)
    for i, card in enumerate(cards):
        with cols[i % 3]:
            toolkit.action_card(*card)

    st.divider()
    st.caption("Authenticity: no readiness score exists until you complete an "
               "assessment; comparisons include assessed states only; policy drafting "
               "never invents budgets, dates or institution names; the Copilot answers "
               "only from the framework and otherwise says it is not available.")
