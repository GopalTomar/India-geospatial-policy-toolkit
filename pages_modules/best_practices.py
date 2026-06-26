"""Best Practices Reference tool — international cases + lessons for your plan."""
import streamlit as st

from core import framework_content, toolkit


def render():
    toolkit.tool_intro(
        "Best Practices Reference",
        "Browse international geospatial-governance cases and the practical lesson each "
        "offers, to inform your roadmap and policy draft.",
        "Nothing — this is a reference library.",
        "Concise case studies with a transferable lesson each.")
    for name, summary, lesson in framework_content.BEST_PRACTICES:
        with st.container(border=True):
            st.subheader(name)
            st.write(summary)
            st.success(f"Key lesson: {lesson}")
    st.divider()
    toolkit.next_action("Apply these lessons in your implementation roadmap.",
                        "roadmap_generator", "Go to Roadmap Generator")
