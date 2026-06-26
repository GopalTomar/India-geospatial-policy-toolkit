"""Phased roadmap (Year 1/2/3/5 + KPIs) for a capacity tier, from the framework."""
from core import framework_content


def build_roadmap(tier, readiness=None, compliance=None):
    """Phased roadmap for the tier. If a real assessment (and optional compliance)
    is supplied, the foundational fixes it flagged are folded into Year 1 — ahead
    of the templated ambitions — so the plan never skips the gaps the assessment
    itself identified. Nothing is invented: the folded items restate the weakest
    self-rated dimensions and any missing legal components as first-year tasks.
    """
    tier = tier if tier in framework_content.ROADMAP_TIERS else "Emerging"
    horizons = {k: list(v) for k, v in framework_content.ROADMAP_TIERS[tier].items()}
    actions = priority_actions(readiness, compliance)
    if actions:
        first = next(iter(horizons))  # "Year 1"
        foundational = [f"Foundational (from gap analysis): {a}" for a in actions]
        horizons[first] = foundational + horizons[first]
    return {
        "tier": tier,
        "horizons": horizons,
        "kpis": framework_content.ROADMAP_KPIS,
        "priority_actions": actions,
        "year1_key": next(iter(horizons)),
    }


def priority_actions(readiness=None, compliance=None, weak_below=70):
    """Concrete 'address first' actions reconciled with the State/UT's OWN diagnosis.

    Derived only from real artifacts: the self-assessed dimension scores and any
    legal components the user marked 'not in place'. Nothing is invented — these
    simply restate the weakest self-rated areas as actions so the phased plan does
    not skip the gaps the assessment itself flagged.
    """
    actions = []
    if compliance and compliance.get("gaps"):
        for c in compliance["gaps"]:
            actions.append(f"Establish the missing legal component: {c}.")
    if readiness and readiness.get("dimension_scores"):
        ds = readiness["dimension_scores"]
        weak = sorted(((s, d) for d, s in ds.items() if s < weak_below))
        if not weak:  # everything already strong — name the next-lowest as the focus
            lo_d, lo_s = min(ds.items(), key=lambda kv: kv[1])
            weak = [(lo_s, lo_d)]
        for s, d in weak:
            actions.append(f"Strengthen '{d}' — lowest self-rated area at {s}/100.")
    return actions