"""
Shared, professional Plotly chart helpers with a consistent institutional theme
(maroon / orange / teal palette, clean white template, fixed 0-100 scales, data
labels, rich hover). Used by the Benchmarking and Readiness tools so every visual
looks the same and reads like a policy product, not a generic dashboard.

All helpers return a plotly Figure; callers render with st.plotly_chart(fig,
use_container_width=True). If plotly is missing, callers fall back to st-native.
"""
PRIMARY = "#8C1D2C"      # deep maroon
ACCENT = "#D9822B"       # muted orange
INK = "#1F2024"
GRID = "#E7E1D8"
FONT = "Segoe UI, Inter, system-ui, sans-serif"

# Capacity tiers -> fixed, meaningful colours.
TIER_COLORS = {"Emerging": "#D9822B", "Developing": "#2A7DA0", "Advanced": "#1F7A3D"}
# Distinct series colours for multi-state comparisons.
SERIES = ["#8C1D2C", "#2A7DA0", "#D9822B", "#1F7A3D", "#6B4E9E", "#0E7C7B",
          "#B5651D", "#3C6E47"]


def _base(fig, title=None, height=430):
    fig.update_layout(
        template="plotly_white",
        title=dict(text=title, x=0.01, xanchor="left",
                   font=dict(size=16, color=PRIMARY)) if title else None,
        font=dict(family=FONT, size=13, color=INK),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=50, r=30, t=56 if title else 24, b=44),
        height=height, hoverlabel=dict(font_size=13, font_family=FONT),
        legend=dict(orientation="h", yanchor="bottom", y=1.02,
                    xanchor="right", x=1, title_text=""),
    )
    return fig


def composite_bar(df):
    """df columns: 'State/UT', 'Composite', 'Tier'. Sorted, labelled, tier-coloured."""
    import plotly.express as px
    d = df.sort_values("Composite", ascending=False).copy()
    d["label"] = d["Composite"].round(0).astype(int).astype(str)
    fig = px.bar(d, x="State/UT", y="Composite", color="Tier",
                 color_discrete_map=TIER_COLORS, text="label",
                 category_orders={"State/UT": d["State/UT"].tolist()})
    fig.update_traces(
        textposition="outside", textfont=dict(size=13, color=INK),
        marker_line_color="white", marker_line_width=1.2, width=0.45, cliponaxis=False,
        hovertemplate="<b>%{x}</b><br>Composite readiness: %{y:.0f}/100<extra></extra>")
    fig.update_yaxes(range=[0, 112], title="Composite readiness (0–100)",
                     gridcolor=GRID, zeroline=False, dtick=20)
    fig.update_xaxes(title=None, tickangle=0)
    fig.update_layout(bargap=0.6)
    return _base(fig, "Composite readiness — assessed States/UTs", 440)


def dimension_radar(dim_rows, dim_order):
    """dim_rows: list of {'State/UT','Dimension','Score'}; dim_order: dimension list."""
    import plotly.graph_objects as go
    states = []
    for r in dim_rows:
        if r["State/UT"] not in states:
            states.append(r["State/UT"])
    short = [_short_dim(d) for d in dim_order]
    fig = go.Figure()
    for i, s in enumerate(states):
        by_dim = {r["Dimension"]: r["Score"] for r in dim_rows if r["State/UT"] == s}
        vals = [by_dim.get(d, 0) for d in dim_order]
        col = SERIES[i % len(SERIES)]
        fig.add_trace(go.Scatterpolar(
            r=vals + [vals[0]], theta=short + [short[0]], name=s, fill="toself",
            opacity=0.35, line=dict(color=col, width=2.4),
            marker=dict(size=6, color=col),
            hovertemplate="<b>" + s + "</b><br>%{theta}: %{r:.0f}/100<extra></extra>"))
    fig.update_layout(polar=dict(
        bgcolor="rgba(0,0,0,0)",
        radialaxis=dict(range=[0, 100], tickvals=[0, 25, 50, 75, 100],
                        gridcolor=GRID, tickfont=dict(size=10, color="#888")),
        angularaxis=dict(gridcolor=GRID, tickfont=dict(size=11, color=INK))))
    return _base(fig, "Dimension comparison (0–100)", 470)


def readiness_radar(dim_scores):
    """Single-state radar across the 6 readiness dimensions."""
    import plotly.graph_objects as go
    dims = list(dim_scores.keys())
    short = [_short_dim(d) for d in dims]
    vals = list(dim_scores.values())
    fig = go.Figure(go.Scatterpolar(
        r=vals + [vals[0]], theta=short + [short[0]], fill="toself",
        line=dict(color=PRIMARY, width=2.6), opacity=0.45,
        marker=dict(size=7, color=PRIMARY),
        hovertemplate="%{theta}: %{r:.0f}/100<extra></extra>"))
    fig.update_layout(polar=dict(
        bgcolor="rgba(0,0,0,0)",
        radialaxis=dict(range=[0, 100], tickvals=[0, 25, 50, 75, 100],
                        gridcolor=GRID, tickfont=dict(size=10, color="#888")),
        angularaxis=dict(gridcolor=GRID, tickfont=dict(size=11, color=INK))))
    return _base(fig, "Readiness by dimension", 430)


def dimension_barh(dim_scores):
    """Horizontal bars for the 6 dimensions, coloured by score, with labels."""
    import plotly.graph_objects as go
    dims = list(dim_scores.keys())[::-1]
    vals = [dim_scores[d] for d in dims]
    colors = [_score_color(v) for v in vals]
    fig = go.Figure(go.Bar(
        x=vals, y=dims, orientation="h", marker=dict(color=colors),
        text=[f"{v:.0f}" for v in vals], textposition="outside",
        textfont=dict(size=12, color=INK), cliponaxis=False,
        hovertemplate="%{y}: %{x:.0f}/100<extra></extra>"))
    fig.update_xaxes(range=[0, 112], gridcolor=GRID, dtick=20, title="Score (0–100)")
    fig.update_yaxes(title=None)
    return _base(fig, "Dimension scores", 360)


def score_gauge(composite, tier):
    """Composite readiness gauge with tier bands."""
    import plotly.graph_objects as go
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=composite,
        number=dict(suffix="/100", font=dict(size=34, color=PRIMARY)),
        title=dict(text=f"Capacity tier: <b>{tier}</b>", font=dict(size=14, color=INK)),
        gauge=dict(
            axis=dict(range=[0, 100], tickvals=[0, 40, 70, 100],
                      tickfont=dict(size=11, color="#888")),
            bar=dict(color=TIER_COLORS.get(tier, PRIMARY), thickness=0.28),
            bgcolor="rgba(0,0,0,0)", borderwidth=0,
            steps=[dict(range=[0, 40], color="#FBEBD8"),
                   dict(range=[40, 70], color="#DCEBF2"),
                   dict(range=[70, 100], color="#DDF0E0")],
            threshold=dict(line=dict(color=PRIMARY, width=3), value=composite))))
    return _base(fig, None, 280)


# ---------------------------------------------------------------------------
def _short_dim(d):
    return {
        "Institutional & Governance": "Institutional",
        "Data Infrastructure & Standards": "Data & Standards",
        "Technology & Platforms": "Technology",
        "Human Capacity & Skills": "Capacity",
        "Legal, Privacy & Sharing": "Legal & Privacy",
        "Applications & Citizen Services": "Applications",
    }.get(d, d)


def _score_color(v):
    if v >= 70:
        return TIER_COLORS["Advanced"]
    if v >= 40:
        return TIER_COLORS["Developing"]
    return TIER_COLORS["Emerging"]
