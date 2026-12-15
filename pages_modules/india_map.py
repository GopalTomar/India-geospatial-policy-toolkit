"""
Interactive India map with multiple base layers (Street / Satellite / Terrain /
Light / Dark) switchable via a layer control, a choropleth/category overlay keyed
robustly to whatever property names your GeoJSON uses, hover tooltips, and an
optional district-boundary overlay.

Rendering uses st.iframe(map.get_root().render(), ...) which
renders reliably across streamlit-folium versions (the previous st_folium(width=None)
call could collapse to zero size and show a blank area).
"""
import os
import re

import streamlit as st

import config
from core import data_loader, geojson_loader

_COLOR_FIELDS = {
    "None (boundaries only)": None,
    "Geography type": "geography_type",
    "Economy type": "economy_type",
    "Population density": "population_density",
    "Literacy rate (2011)": "literacy_rate",
    "Forest cover % (where available)": "forest_cover_pct",
    "SDG score (where available)": "sdg_score",
}
_NUMERIC = {"population_density", "literacy_rate", "forest_cover_pct", "sdg_score"}

# CSV name -> alternate spellings seen in common India GeoJSONs.
_ALIASES = {
    "odisha": {"orissa"},
    "uttarakhand": {"uttaranchal"},
    "puducherry": {"pondicherry"},
    "delhi": {"nct of delhi", "nationalcapitalterritoryofdelhi", "delhincr"},
    "telangana": {"telengana"},
    "andaman and nicobar islands": {"andamannicobarislands", "andamanandnicobar"},
    "dadra and nagar haveli and daman and diu":
        {"dadraandnagarhaveli", "damananddiu", "dadranagarhaveli"},
    "jammu and kashmir": {"jammukashmir", "jandk"},
}
_CATEGORY_COLORS = [
    "#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2",
    "#EECA3B", "#B279A2", "#FF9DA6", "#9D755D", "#BAB0AC",
]


def _norm(s):
    s = str(s).lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def _norm_with_alias(s):
    n = _norm(s)
    for canon, alts in _ALIASES.items():
        if n == _norm(canon) or n in {_norm(a) for a in alts}:
            return _norm(canon)
    return n


def _fmt_metric(field, val):
    """Tooltip value: forest as XX.XX%, literacy as %, scores/density as int."""
    if val is None:
        return "Data not available"
    if not isinstance(val, (int, float)):
        return str(val)
    if field in ("forest_cover_pct", "literacy_rate"):
        return f"{float(val):.2f}%"
    if field in ("sdg_score", "population_density"):
        return f"{int(round(float(val)))}"
    return f"{float(val):g}"


def render():
    from core import toolkit
    toolkit.tool_intro(
        "India Map / State Selector",
        "See every State/UT on an interactive map (Street, Satellite, Terrain, Light, "
        "Dark base layers) coloured by geography, economy or indicators, and set your "
        "working State/UT for the rest of the toolkit.",
        "Pick a State/UT below the map (optional: choose a metric to colour by).",
        "A visual overview and a selected working State/UT.",
        step="select")
    df = data_loader.load_states()

    c1, c2 = st.columns([2, 1])
    field_label = c1.selectbox("Colour by", list(_COLOR_FIELDS.keys()), index=1)
    field = _COLOR_FIELDS[field_label]
    show_districts = c2.checkbox("Show district boundaries", value=False)

    try:
        import folium  # noqa: F401
    except ImportError:
        st.warning("`folium` is not installed — showing a data view. "
                   "Install it with `pip install folium`.")
        _render_fallback(df, field, field_label)
        return

    gj = geojson_loader.load_states_geojson()
    if gj is None:
        st.warning("State boundary GeoJSON not found at "
                   "`data/geojson/india_states.geojson` — showing a data view.")
        _render_fallback(df, field, field_label)
        return

    html, matched, total = _build_map(df, gj, field, field_label, show_districts)
    st.iframe(html, height=580)   # map HTML is built only from repository data

    if field is not None:
        st.caption(f"Matched {matched}/{total} GeoJSON features to dataset rows. "
                   "Use the layer control (top-right of the map) to switch between "
                   "Street, Satellite, Terrain, Light and Dark base maps.")
    else:
        st.caption("Use the layer control (top-right of the map) to switch base maps.")

    st.divider()
    name = st.selectbox("Set your working State/UT", data_loader.state_names(),
                        index=data_loader.state_names().index(toolkit.active_state())
                        if toolkit.active_state() in data_loader.state_names() else 0)
    if st.button("Use this State/UT & continue", type="primary"):
        toolkit.set_active_state(name)
        toolkit.nav_to("state_explorer")

    if toolkit.active_state():
        toolkit.next_action(
            f"Build the policy context for {toolkit.active_state()}.",
            "state_explorer", "Go to State Context Builder")


def _build_map(df, gj, field, label, show_districts):
    import branca.colormap as cm
    import folium

    m = folium.Map(location=[22.6, 80.0], zoom_start=4, tiles=None, control_scale=True)

    # --- Base layers (the "different formats") ---
    folium.TileLayer("OpenStreetMap", name="Street", show=True).add_to(m)
    folium.TileLayer("CartoDB positron", name="Light", show=False).add_to(m)
    folium.TileLayer("CartoDB dark_matter", name="Dark", show=False).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri", name="Satellite", show=False, max_zoom=19).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
        attr="Tiles &copy; Esri", name="Terrain", show=False, max_zoom=19).add_to(m)

    feats = gj.get("features", [])
    total = len(feats)
    name_key = _detect_name_key(gj, data_loader.state_names())

    # Build {normalized_name: value} from the dataset.
    value_map, present = {}, {}
    for _, row in df.iterrows():
        key = _norm_with_alias(row["state_name"])
        present[key] = row["state_name"]
        if field is not None:
            v = row.get(field)
            if data_loader.available(v):
                value_map[key] = v

    matched = sum(1 for f in feats
                  if _norm_with_alias(f.get("properties", {}).get(name_key, "")) in present)

    style_fn, legend, _ = _make_style(field, value_map, df, cm)

    def _style(feature):
        nk = _norm_with_alias(feature.get("properties", {}).get(name_key, ""))
        return style_fn(value_map.get(nk))

    # Inject a clean display name + metric onto each feature for the tooltip.
    for f in feats:
        props = f.setdefault("properties", {})
        nk = _norm_with_alias(props.get(name_key, ""))
        props["_state"] = present.get(nk, props.get(name_key, "—"))
        if field is not None:
            props["_metric"] = _fmt_metric(field, value_map.get(nk))

    tooltip_fields = ["_state"] + (["_metric"] if field is not None else [])
    tooltip_aliases = ["State/UT:"] + ([f"{label}:"] if field is not None else [])
    folium.GeoJson(
        gj, name="States/UTs", style_function=_style,
        highlight_function=lambda x: {"weight": 2.5, "color": "#222", "fillOpacity": 0.85},
        tooltip=folium.GeoJsonTooltip(fields=tooltip_fields, aliases=tooltip_aliases, sticky=True),
    ).add_to(m)

    if legend is not None:
        legend.caption = label
        legend.add_to(m)

    if show_districts:
        dgj = _load_districts()
        if dgj is not None:
            folium.GeoJson(
                dgj, name="Districts",
                style_function=lambda x: {"color": "#666", "weight": 0.4, "fillOpacity": 0.0},
            ).add_to(m)

    folium.LayerControl(collapsed=False, position="topright").add_to(m)

    # Folium's map div defaults to height:100%, which collapses to 0 inside an
    # embedded iframe (Leaflet then paints nothing). Force a fixed pixel height
    # and invalidate the size after load so tiles + polygons render reliably.
    map_var = m.get_name()
    m.get_root().header.add_child(folium.Element(
        f"<style>#{map_var} {{height:540px !important; width:100% !important;}}</style>"))
    m.get_root().script.add_child(folium.Element(
        "window.addEventListener('load', function() {"
        f"  setTimeout(function() {{ try {{ {map_var}.invalidateSize(); }} "
        "  catch (e) {} }, 250); });"))
    return m.get_root().render(), matched, total


def _make_style(field, value_map, df, cm):
    """Return (style_fn(value)->dict, legend_or_None, field)."""
    base = {"weight": 0.6, "color": "white", "fillOpacity": 0.75}
    if field is None:
        return (lambda v: {**base, "fillColor": "#4C78A8"}), None, None

    if field in _NUMERIC:
        vals = [v for v in value_map.values() if isinstance(v, (int, float))]
        if not vals:
            return (lambda v: {**base, "fillColor": "#cccccc"}), None, None
        vmin, vmax = min(vals), max(vals)
        if vmin == vmax:
            vmax = vmin + 1
        colormap = cm.linear.YlGnBu_09.scale(vmin, vmax)

        def style(v):
            if v is None or not isinstance(v, (int, float)):
                return {**base, "fillColor": "#dddddd"}
            return {**base, "fillColor": colormap(v)}
        return style, colormap, field

    # Categorical (geography_type / economy_type)
    cats = sorted({str(v) for v in df[field].dropna().unique()})
    cmap = {c: _CATEGORY_COLORS[i % len(_CATEGORY_COLORS)] for i, c in enumerate(cats)}

    def style(v):
        if v is None:
            return {**base, "fillColor": "#dddddd"}
        return {**base, "fillColor": cmap.get(str(v), "#dddddd")}

    return style, _category_legend(cmap), field


def _category_legend(cmap):
    """A small HTML legend element for categorical fills."""
    import branca

    rows = "".join(
        f'<div style="margin:2px 0;"><span style="display:inline-block;width:12px;'
        f'height:12px;background:{color};margin-right:6px;border:1px solid #999;"></span>'
        f'{cat}</div>' for cat, color in cmap.items())
    html = (f'<div style="position:fixed;bottom:24px;left:24px;z-index:9999;'
            f'background:white;padding:8px 10px;border:1px solid #bbb;border-radius:6px;'
            f'font-size:12px;max-height:240px;overflow:auto;">{rows}</div>')
    return _LegendWrapper(branca.element.Element(html))


class _LegendWrapper:
    """Lets a raw HTML legend be .add_to(map) and carry a .caption like a colormap."""
    def __init__(self, element):
        self.element = element
        self.caption = ""

    def add_to(self, m):
        m.get_root().html.add_child(self.element)
        return self


def _detect_name_key(gj, known_names):
    feats = gj.get("features", [])
    if not feats:
        return "name"
    props = feats[0].get("properties", {})
    known = {_norm_with_alias(n) for n in known_names}
    best, best_score = None, -1
    for key in props:
        score = sum(1 for f in feats
                    if _norm_with_alias(f.get("properties", {}).get(key, "")) in known)
        if score > best_score:
            best_score, best = score, key
    if best_score <= 0:  # fall back to common keys
        for k in ("NAME_1", "ST_NM", "st_nm", "state_name", "STATE", "name"):
            if k in props:
                return k
    return best or "name"


def _load_districts():
    path = os.path.join(config.GEOJSON_DIR, "india_districts.geojson")
    if not os.path.exists(path):
        return None
    try:
        import json
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _render_fallback(df, field, label):
    if not field:
        st.dataframe(df[["state_name", "geography_type", "economy_type"]],
                     use_container_width=True, hide_index=True)
        return
    try:
        import plotly.express as px
        if field in _NUMERIC and df[field].notna().any():
            d = df.dropna(subset=[field]).sort_values(field, ascending=False)
            fig = px.bar(d, x="state_name", y=field, title=label)
            fig.update_layout(xaxis_tickangle=-60, height=480)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.dataframe(df.groupby(field)["state_name"].apply(
                lambda s: ", ".join(sorted(s))).rename("States/UTs"),
                use_container_width=True)
    except Exception:  # noqa: BLE001 — any charting failure falls back to the table
        st.dataframe(df[["state_name", field]], use_container_width=True, hide_index=True)
