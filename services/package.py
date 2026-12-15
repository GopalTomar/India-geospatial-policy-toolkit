"""
Assemble the complete 'Policy Toolkit Package' for a State/UT from real artifacts:
context summary, readiness, gap analysis, policy draft, compliance review,
implementation roadmap, best-practice references, and a next-step checklist.

Anything not yet produced by the user is reported as 'not completed' rather than
fabricated.
"""
import streamlit as st

from core import data_loader, db, framework_content
from services import gap_analysis, recommendations
from services import roadmap as roadmap_svc


def _context(name):
    row = data_loader.get_state(name)
    rec = recommendations.for_state(name) or {}
    def g(k):
        v = row.get(k)
        return v if data_loader.available(v) else "Data not available"
    return {
        "name": name,
        "administrative_type": row.get("administrative_type"),
        "geography_type": g("geography_type"),
        "economy_type": g("economy_type"),
        "hazard_profile": g("hazard_profile"),
        "climate_risk_profile": g("climate_risk_profile"),
        "major_industries": g("major_industries"),
        "focus_areas": rec.get("focus_areas", []),
        "priority_sectors": rec.get("priority_sectors", []),
    }


def build_package(name):
    code = data_loader.get_state(name)["state_code"]
    ss = st.session_state

    assessment = db.latest_assessment(code)
    compliance = ss.get("last_compliance") if (ss.get("last_compliance") or {}).get("state") == name else None
    gaps = gap_analysis.analyze(name, compliance)

    # Roadmap: rebuild from the assessed tier with the gap-derived foundational
    # actions folded into Year 1, so the horizons reconcile with the diagnosis.
    rm = ss.get("last_roadmap") if (ss.get("last_roadmap") or {}).get("state") == name else None
    if assessment:
        rm = {"state": name,
              **roadmap_svc.build_roadmap(assessment["tier"], assessment, compliance)}

    # Policy draft: use the user's generated draft if present (do not silently invent).
    draft = ss.get("last_policy") if (ss.get("last_policy") or {}).get("state_name") == name else None

    best = [{"name": n, "summary": s, "lesson": l}
            for n, s, l in framework_content.BEST_PRACTICES]

    checklist = [
        ("Readiness assessment completed", bool(assessment)),
        ("Gaps reviewed", gaps.get("available", False)),
        ("Implementation roadmap generated", bool(rm)),
        ("Policy draft generated", bool(draft)),
        ("Compliance check completed", bool(compliance)),
    ]
    next_steps = [label for label, done in checklist if not done] or \
        ["All core steps complete — review and circulate the package."]

    return {
        "state_name": name,
        "context": _context(name),
        "readiness": assessment,            # None if not done
        "gaps": gaps,
        "roadmap": rm,                      # None if not done
        "draft": draft,                     # None if not done
        "compliance": compliance,           # None if not done
        "best_practices": best,
        "checklist": checklist,
        "next_steps": next_steps,
        "complete": all(done for _, done in checklist),
    }