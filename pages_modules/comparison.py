"""State Benchmarking Tool — compares only States/UTs with completed assessments."""
import streamlit as st

import config
from core import db, data_loader, toolkit, charts


def render():
    toolkit.tool_intro(
        "State Benchmarking Tool",
        "Benchmark readiness across States/UTs — strictly those with a completed "
        "assessment. No fabricated scores; unassessed States/UTs simply do not appear.",
        "Two or more completed Readiness Assessments.",
        "A like-for-like comparison of composite scores and dimension profiles.")

    assessed = db.assessed_states()
    if not assessed:
        st.warning("No assessments yet. Complete the Readiness Assessment Tool first.")
        if st.button("Go to Readiness Assessment", type="primary"):
            toolkit.nav_to("readiness")
        return

    import pandas as pd
    rows = []
    for a in assessed:
        ref = data_loader.get_state_by_code(a["state_code"]) or {}
        rows.append({"State/UT": a["state_name"], "Tier": a["tier"],
                     "Composite": round(a["composite_score"], 1),
                     "Geography": ref.get("geography_type", "—"),
                     "Assessed by": a["created_by"], "On": a["created_at"][:10]})
    df = pd.DataFrame(rows).sort_values("Composite", ascending=False)

    # Headline metrics.
    c1, c2, c3 = st.columns(3)
    c1.metric("States/UTs assessed", len(df))
    c2.metric("Highest composite", f"{df['Composite'].max():.0f}/100",
              df.iloc[0]["State/UT"])
    c3.metric("Average composite", f"{df['Composite'].mean():.0f}/100")

    st.dataframe(
        df, use_container_width=True, hide_index=True,
        column_config={"Composite": st.column_config.ProgressColumn(
            "Composite", min_value=0, max_value=100, format="%d/100")})

    # Composite bar chart.
    try:
        st.plotly_chart(charts.composite_bar(df), use_container_width=True)
    except Exception:
        st.bar_chart(df.set_index("State/UT")["Composite"])

    # Dimension radar.
    if len(assessed) >= 2:
        st.subheader("Dimension comparison")
        pick = st.multiselect("Pick States/UTs to overlay",
                              [a["state_name"] for a in assessed],
                              default=[a["state_name"] for a in assessed[:3]])
        dim_rows = []
        for a in assessed:
            if a["state_name"] in pick:
                for dim, sc in a["dimension_scores"].items():
                    dim_rows.append({"State/UT": a["state_name"],
                                     "Dimension": dim, "Score": sc})
        if dim_rows:
            try:
                st.plotly_chart(charts.dimension_radar(dim_rows, config.READINESS_DIMENSIONS),
                                use_container_width=True)
            except Exception:
                st.dataframe(pd.DataFrame(dim_rows), use_container_width=True, hide_index=True)
        else:
            st.caption("Select at least one State/UT to draw the radar.")

    st.divider()
    toolkit.next_action("Export the complete policy package for your working State/UT.",
                        "exporter", "Go to Policy Package Exporter")
