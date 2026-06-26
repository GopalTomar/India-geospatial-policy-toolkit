"""
Assemble an 11-section Model State Geospatial Policy. Never fabricates state
facts/budgets/dates; unknown specifics are written in general enabling terms.
"""
from core import framework_content, llm, data_loader
from services import recommendations

SECTIONS = [
    "Preamble & Vision",
    "Objectives",
    "Guiding Principles",
    "Institutional Framework & Governance",
    "Spatial Data Infrastructure & Standards",
    "Data Sharing, Privacy & Security",
    "Capacity Building & Skills",
    "Geospatial Enterprise & Start-ups",
    "Citizen Services & Applications",
    "Implementation Roadmap & KPIs",
    "Monitoring, Review & Sustainability",
]


def _template_section(title, state, rec, tier_roadmap):
    o = framework_content.OBJECTIVES
    p = framework_content.GUIDING_PRINCIPLES
    if title == "Objectives":
        return "\n".join(f"- {x}" for x in o)
    if title == "Guiding Principles":
        return "\n".join(f"- {x}" for x in p)
    if title == "Spatial Data Infrastructure & Standards":
        return ("Establish a state Spatial Data Infrastructure with a single source of "
                "truth, common standards and a metadata catalogue. Priority geospatial "
                "focus areas for this state: " + ", ".join(rec["focus_areas"]) + ".")
    if title == "Geospatial Enterprise & Start-ups":
        return ("Enable a local geospatial enterprise base through incubation, data access "
                "and government procurement. Indicative opportunities: "
                + ", ".join(rec["entrepreneurship"]) + ".")
    if title == "Citizen Services & Applications":
        return ("Deliver location-based citizen services. Indicative use cases: "
                + ", ".join(rec["citizen_use_cases"]) + ".")
    if title == "Implementation Roadmap & KPIs" and tier_roadmap:
        lines = [f"Capacity tier: {tier_roadmap['tier']}"]
        for horizon, items in tier_roadmap["horizons"].items():
            lines.append(f"{horizon}: " + "; ".join(items))
        lines.append("KPIs: " + "; ".join(tier_roadmap["kpis"]))
        return "\n".join(lines)
    if title == "Preamble & Vision":
        return (f"This policy operationalises the State Geospatial Policy Framework for "
                f"{state} in alignment with the National Geospatial Policy, 2022, to make "
                f"geospatial data a public good and enable evidence-based governance.")
    # Generic enabling text for remaining sections.
    return ("This section is established in general enabling terms; state-specific "
            "institutions, budgets and timelines are to be filled by the competent "
            "authority and are not assumed here.")


def build_policy(state_name, tier_roadmap=None):
    rec = recommendations.for_state(state_name) or {
        "focus_areas": [], "entrepreneurship": [], "citizen_use_cases": []}
    sections = []
    for title in SECTIONS:
        body = _template_section(title, state_name, rec, tier_roadmap)
        # Optional LLM polish, strictly grounded; falls back to template.
        prompt = (f"Draft the '{title}' section of a State Geospatial Policy for "
                  f"{state_name}. Base it on this framework material:\n{body}\n"
                  "Keep it concise and in general enabling terms.")
        polished = llm.synthesize_policy(prompt)
        sections.append({"title": title, "body": polished or body,
                         "ai_generated": bool(polished)})
    return {"state_name": state_name, "sections": sections,
            "ai_used": llm.available()}
