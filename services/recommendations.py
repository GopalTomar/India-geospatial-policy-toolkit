"""
Recommendation engine. Primary path reads pre-computed recommendations from the
dataset (state_reference / recommendations CSV). It can also re-derive focus areas
live from geography x economy x hazard x urbanization, matching methodology §4.
"""
from core import data_loader

GEO_FOCUS = {
    "Mountainous and Hilly": ["Landslide Monitoring", "Watershed Management", "Forest Monitoring", "Transport Planning"],
    "Coastal": ["Coastal Zone Management", "Fisheries Mapping", "Mangrove Monitoring", "Cyclone Preparedness"],
    "Island Territory": ["Coastal Zone Management", "Marine Resource Mapping", "Cyclone & Tsunami Preparedness", "Connectivity Planning"],
    "Arid and Semi-Arid": ["Groundwater Mapping", "Drought Monitoring", "Desertification Tracking", "Watershed Management"],
    "Flood Prone": ["Flood Early Warning Systems", "Floodplain Zoning", "River Morphology Monitoring", "Risk Assessment"],
    "Plateau": ["Mineral & Resource Mapping", "Watershed Management", "Forest Monitoring", "Land Use Planning"],
    "Forest Dominated": ["Forest Monitoring", "Biodiversity Mapping", "Watershed Management", "Carbon Stock Assessment"],
    "Mixed Geography": ["Land Use Planning", "Watershed Management", "Infrastructure Planning", "Disaster Risk Assessment"],
}
ECON_FOCUS = {
    "Agricultural": ["Precision Agriculture", "Crop Monitoring", "Irrigation Planning", "Soil Health"],
    "Industrial and Manufacturing": ["Logistics Optimization", "Utility Mapping", "Infrastructure Planning"],
    "Technology and Services": ["Digital Twins", "Smart Cities", "Urban GIS"],
    "Tourism Driven": ["Tourism Circuit Mapping", "Heritage & Asset Mapping", "Carrying-Capacity Planning"],
    "Resource Based": ["Mineral & Resource Mapping", "Mine Reclamation Monitoring", "Utility Mapping"],
    "Mixed Economy": ["Land Use Planning", "Logistics Optimization", "Urban GIS"],
}
HAZARD_FOCUS = ["Early Warning Systems", "Risk Assessment", "Climate Adaptation"]
URBAN_FOCUS = ["Digital Twins", "Smart Cities", "Urban GIS"]
_HAZARD_KEYS = ("cyclone", "flood", "earthquake", "landslide", "tsunami", "drought", "glof")


def derive_focus_areas(geography_type, economy_type, hazard_profile, urban_pct):
    focus = list(GEO_FOCUS.get(geography_type, []))
    for f in ECON_FOCUS.get(economy_type, []):
        if f not in focus:
            focus.append(f)
    if hazard_profile and any(k in str(hazard_profile).lower() for k in _HAZARD_KEYS):
        focus += [f for f in HAZARD_FOCUS if f not in focus]
    try:
        if urban_pct is not None and float(urban_pct) >= 40:
            focus += [f for f in URBAN_FOCUS if f not in focus]
    except (TypeError, ValueError):
        pass
    return focus


def for_state(name):
    """Return the recommendation bundle for a state (from dataset, with live check)."""
    row = data_loader.get_state(name)
    if row is None:
        return None
    urb = row.get("urban_population_pct")
    live = derive_focus_areas(row.get("geography_type"), row.get("economy_type"),
                              row.get("hazard_profile"), urb)
    return {
        "state_name": name,
        "geography_type": row.get("geography_type"),
        "economy_type": row.get("economy_type"),
        "focus_areas": data_loader.split_multi(row.get("recommended_geospatial_focus_areas")) or live,
        "priority_sectors": data_loader.split_multi(row.get("recommended_priority_sectors")),
        "citizen_use_cases": data_loader.split_multi(row.get("recommended_citizen_use_cases")),
        "entrepreneurship": data_loader.split_multi(row.get("recommended_entrepreneurship_opportunities")),
    }
