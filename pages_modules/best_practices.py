"""Best Practices reference: sourced Indian precedents and international case summaries.

Reference only: nothing here is ever used as a State's own evidence. International
summaries have no documented source yet and are labelled so.
"""
import streamlit as st

from core import content, framework_content, toolkit
from ui.format import md


def render():
    toolkit.tool_intro(
        "Best Practices Reference",
        "Browse geospatial-governance precedents and the practical lesson each offers, to "
        "inform your roadmap and policy draft.",
        "Nothing — this is a reference library.",
        "Sourced Indian precedents and labelled international case summaries.")
    st.info("Reference only. These documents and cases are never used as your State's own "
            "evidence; cite your State's instruments in the questionnaire.")

    st.subheader("Indian precedents (official sources)")
    for src in content.best_practice_sources():
        with st.container(border=True):
            st.markdown(f"**{md(src['title'])}**")
            st.markdown(f"Source: [{md(src['url'])}]({src['url']})")

    st.subheader("International cases")
    st.caption(f"{framework_content.UNVERIFIED_LABEL}. These summaries were carried over "
               "from an earlier version without documented sources; check the original "
               "material before relying on them.")
    for name, summary, lesson in framework_content.BEST_PRACTICES:
        with st.container(border=True):
            st.markdown(f"**{md(name)}**")
            st.caption(framework_content.UNVERIFIED_LABEL)
            st.write(summary)
            st.markdown(f"*Key lesson:* {md(lesson)}")
    st.divider()
    toolkit.next_action("Record your State's current position, with evidence.",
                        "assessment", "Go to the questionnaire")
