"""
State Explorer: per-State/UT profile + framework-derived recommendations.

Geography type, economy type, hazards, crops, industries, demographics and
recommendations all come from the seed dataset (data/seed/state_reference.csv).
A user can optionally OVERRIDE economy type / development priorities — those
overrides take precedence only when set; otherwise the dataset value is shown.
'Data not available' appears only when a field is genuinely NULL in the dataset
(e.g. volatile economics not yet filled, or development_priorities until set).
"""
import streamlit as st

from core import data_loader, db
from services import recommendations

DNA = "Data not available"


def _show(value):
    return value if data_loader.available(value) else DNA


def _num(value, suffix=""):
    return f"{value}{suffix}" if data_loader.available(value) else DNA


def _pct2(value):
    """Forest-cover style: 'XX.XX%' or 'Data not available'."""
    return f"{float(value):.2f}%" if data_loader.available(value) else DNA


def _int(value):
    """SDG style: whole number or 'Data not available'."""
    return f"{int(round(float(value)))}" if data_loader.available(value) else DNA


def render():
    from core import toolkit
    toolkit.tool_intro(
        "State Context Builder",
        "Establish the policy context for a State/UT — geography, economy, hazards, "
        "demographics and framework-derived focus areas — used to seed every later tool.",
        "A selected State/UT (optionally set economy/priorities overrides).",
        "A context summary; sets the working State/UT for the workflow.",
        step="context")

    names = data_loader.state_names()
    default = toolkit.active_state() or names[0]
    idx = names.index(default) if default in names else 0
    name = st.selectbox("Active State/UT", names, index=idx)
    toolkit.set_active_state(name)

    row = data_loader.get_state(name)
    if row is None:
        st.error(f"'{name}' not found in the dataset.")
        return
    code = row["state_code"]

    # Optional user overrides (only used when actually set).
    ov = db.get_state_attributes(code) or {}
    economy = ov.get("economy_type") or row.get("economy_type")
    priorities = ov.get("development_priorities") or row.get("development_priorities")

    st.header(f"{name} ({row.get('administrative_type', 'State')})")

    # --- Profile cards ---
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Geography profile")
        st.info(
            f"**Geography type:** {_show(row.get('geography_type'))}\n\n"
            f"**Hazard profile:** {_show(row.get('hazard_profile'))}\n\n"
            f"**Climate risk:** {_show(row.get('climate_risk_profile'))}\n\n"
            f"**Major crops:** {_show(row.get('major_crops'))}"
        )
    with c2:
        st.subheader("Economic profile")
        st.info(
            f"**Economy type:** {_show(economy)}\n\n"
            f"**Dominant sectors:** {_show(row.get('dominant_economic_sectors'))}\n\n"
            f"**Major industries:** {_show(row.get('major_industries'))}\n\n"
            f"**Tourism / Startup / Digital-gov:** "
            f"{_show(row.get('tourism_strength'))} / "
            f"{_show(row.get('startup_ecosystem_strength'))} / "
            f"{_show(row.get('digital_governance_maturity'))}"
        )

    st.subheader("Framework-based priorities")
    if data_loader.available(priorities):
        st.info(f"**Development priorities:** {priorities}")
    else:
        st.info("**Development priorities:** not set yet — add them below "
                "(kept separate from sourced data, by design).")

    # --- Demographics (Census 2011) ---
    st.subheader("Demographics & indicators")
    m1, m2, m3, m4 = st.columns(4)
    pop = row.get("population")
    m1.metric("Population (2011)",
              f"{int(pop):,}" if data_loader.available(pop) else DNA)
    m1.metric("Density /sq km", _num(row.get("population_density")))
    m2.metric("Literacy (2011)", _num(row.get("literacy_rate"), "%"))
    m2.metric("Urban (2011)", _num(row.get("urban_population_pct"), "%"))
    m3.metric("Forest cover", _pct2(row.get("forest_cover_pct")))
    m3.metric("SDG score", _int(row.get("sdg_score")))
    ra = db.latest_assessment(code)
    m4.metric("Readiness tier", ra["tier"] if ra else DNA)
    m4.metric("Readiness score", f"{ra['composite_score']}/100" if ra else DNA)

    _src = []
    if data_loader.available(row.get("forest_cover_pct")):
        _src.append(f"Forest cover: {_show(row.get('forest_cover_source'))}")
    if data_loader.available(row.get("sdg_score")):
        _src.append(f"SDG: {_show(row.get('sdg_source'))}")
    if _src:
        st.caption("Sources — " + " · ".join(_src)
                   + ". Demographics: Census 2011. Blank indicators show "
                   "'Data not available' (never guessed).")

    # --- Recommendations (framework-derived from the dataset) ---
    st.subheader("Recommended geospatial applications")
    rec = recommendations.for_state(name)
    if rec and rec["focus_areas"]:
        st.write(" · ".join(rec["focus_areas"]))
        with st.expander("Priority sectors, citizen use cases & entrepreneurship"):
            st.markdown("**Priority sectors:** " + (", ".join(rec["priority_sectors"]) or DNA))
            st.markdown("**Citizen use cases:** " + (", ".join(rec["citizen_use_cases"]) or DNA))
            st.markdown("**Entrepreneurship:** " + (", ".join(rec["entrepreneurship"]) or DNA))
    else:
        st.info("No recommendations derived for this State/UT.")

    # --- Optional: user-set attributes ---
    st.divider()
    with st.expander("✏️ Set / update this state's attributes (stored as user-set)"):
        econ_opts = ["Agricultural", "Industrial and Manufacturing", "Technology and Services",
                     "Tourism Driven", "Resource Based", "Mixed Economy"]
        e_idx = econ_opts.index(economy) if economy in econ_opts else len(econ_opts) - 1
        new_econ = st.selectbox("Economy type", econ_opts, index=e_idx)
        new_pri = st.text_input("Development priorities (comma-separated)",
                                value=priorities if data_loader.available(priorities) else "")
        who = st.text_input("Your name/role (for attribution)", value="")
        if st.button("Save attributes"):
            db.set_state_attributes(code, new_econ, new_pri, who)
            st.success("Saved. These values are stamped as user-set and now override "
                       "the dataset defaults for this State/UT.")
            st.rerun()

    toolkit.mark_done("context", name)
    st.divider()
    toolkit.next_action(
        f"Assess {name}'s geospatial readiness to get a capacity tier.",
        "readiness", "Go to Readiness Assessment")
