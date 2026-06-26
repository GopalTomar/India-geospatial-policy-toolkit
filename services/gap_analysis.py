"""
Gap analysis: synthesises gaps across institutional, data, technology, capacity,
legal and implementation dimensions from REAL artifacts only:
  * the user's completed Readiness Assessment (per-dimension + per-question),
  * an optional Legal Compliance result the user produced,
  * factual NULLs in the dataset (missing official statistics).

No gaps are invented. If there is no assessment, the function says so.
"""
from core import db, data_loader, framework_content

# Map readiness dimensions -> gap categories.
_DIM_TO_CATEGORY = {
    "Institutional & Governance": "Institutional",
    "Data Infrastructure & Standards": "Data",
    "Technology & Platforms": "Technology",
    "Human Capacity & Skills": "Capacity",
    "Legal, Privacy & Sharing": "Legal",
    "Applications & Citizen Services": "Implementation",
}
_WEAK_DIM = 50.0      # dimension score below this is a gap area
_WEAK_ANSWER = 2      # per-question answer (0..4) at/below this is a specific gap


def analyze(state_name, compliance=None):
    row = data_loader.get_state(state_name)
    if row is None:
        return {"available": False, "reason": "State/UT not found."}
    code = row["state_code"]
    assessment = db.latest_assessment(code)
    if not assessment:
        return {"available": False,
                "reason": "No readiness assessment on file. Complete the Readiness "
                          "Assessment Tool first — gaps are derived from your answers."}

    categories = {c: [] for c in
                  ["Institutional", "Data", "Technology", "Capacity", "Legal", "Implementation"]}
    dim_scores = assessment["dimension_scores"]
    responses = assessment.get("responses", {})

    for dim, score in dim_scores.items():
        cat = _DIM_TO_CATEGORY.get(dim, "Implementation")
        if score < _WEAK_DIM:
            categories[cat].append(f"Overall weakness in '{dim}' (score {score}/100).")
        # Specific weak questions (the user's own low answers).
        qs = framework_content.READINESS_QUESTIONS.get(dim, [])
        ans = responses.get(dim, [])
        for q, a in zip(qs, ans):
            if isinstance(a, int) and a <= _WEAK_ANSWER:
                categories[cat].append(f"{q} (self-rated {a}/4).")

    # Legal gaps from a compliance result, if the user produced one.
    if compliance and compliance.get("gaps"):
        for g in compliance["gaps"]:
            categories["Legal"].append(f"Legal component not in place: {g}.")

    # Official statistics that are NULL in the dataset — NOT capability gaps.
    # Kept in a separate list so a reader doesn't mistake "data not yet sourced"
    # for a weakness in the State/UT's geospatial readiness.
    data_fields = {
        "gsdp_rs_crore": "GSDP — source: MOSPI",
        "per_capita_income_rs": "Per-capita income — source: MOSPI / RBI",
        "internet_penetration_pct": "Internet penetration — source: TRAI",
        "ease_of_doing_business_rank": "Ease-of-doing-business rank — source: DPIIT",
        "forest_cover_pct": "Forest cover % — source: ISFR 2023 Vol II",
    }
    data_to_source = [msg for f, msg in data_fields.items()
                      if not data_loader.available(row.get(f))]

    total = sum(len(v) for v in categories.values())
    composite = assessment["composite_score"]
    return {
        "available": True,
        "state_name": state_name,
        "state_code": code,
        "tier": assessment["tier"],
        "composite": composite,
        "band": tier_band(assessment["tier"], composite),
        "assessed_by": assessment.get("created_by"),
        "assessed_on": (assessment.get("created_at") or "")[:10],
        "categories": categories,
        "total_gaps": total,
        "data_to_source": data_to_source,
        "compliance_used": bool(compliance and compliance.get("gaps") is not None),
        "summary": (f"{state_name} is at the '{assessment['tier']}' tier "
                    f"({composite}/100). {total} capability-gap item(s) identified "
                    f"across {sum(1 for v in categories.values() if v)} categories. "
                    f"{len(data_to_source)} official statistic(s) still to be sourced."),
    }


def tier_band(tier, composite):
    """Where the score sits inside its tier band: lower / mid / upper."""
    import config
    rng = config.TIER_THRESHOLDS.get(tier)
    if not rng:
        return ""
    lo, hi = rng[0], min(rng[1], 100)
    span = (hi - lo) / 3.0 or 1
    pos = (composite - lo)
    if pos < span:
        return "lower band"
    if pos < 2 * span:
        return "mid band"
    return "upper band"
