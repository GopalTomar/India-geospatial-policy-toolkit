import config
from core import db
from services import gap_analysis, scoring, classifier
from exporters import markdown_exporter


def _seed_assessment(code="IN-KL", name="Kerala", lo=1):
    resp = {d: [lo, lo, lo, lo] for d in config.READINESS_DIMENSIONS}
    comp, dims = scoring.score_assessment(resp)
    tier = classifier.classify_tier(comp)
    db.save_assessment(code, name, comp, tier, dims, resp, "pytest")
    return comp, tier


def test_gap_requires_assessment():
    res = gap_analysis.analyze("Goa")  # no assessment for Goa
    assert res["available"] is False


def test_gap_after_assessment():
    db.init_db()
    _seed_assessment()
    res = gap_analysis.analyze("Kerala")
    assert res["available"] is True
    # Low answers -> gaps in multiple categories
    assert res["total_gaps"] > 0
    assert set(res["categories"]) == {"Institutional", "Data", "Technology",
                                       "Capacity", "Legal", "Implementation"}


def test_package_markdown_handles_missing_sections():
    pkg = {
        "state_name": "Kerala",
        "context": {"administrative_type": "State", "geography_type": "Coastal",
                    "economy_type": "Mixed Economy", "hazard_profile": "Floods",
                    "climate_risk_profile": "Sea-level rise",
                    "major_industries": "Tourism", "focus_areas": ["Coastal Zone Management"],
                    "priority_sectors": []},
        "readiness": None, "gaps": {"available": False, "reason": "no assessment"},
        "draft": None, "compliance": None, "roadmap": None,
        "best_practices": [{"name": "Singapore", "summary": "OneMap", "lesson": "Single platform"}],
        "checklist": [("Readiness assessment completed", False)],
        "next_steps": ["Readiness assessment completed"], "complete": False,
    }
    md = markdown_exporter.package_to_markdown(pkg)
    assert "State Geospatial Policy Toolkit Package" in md
    assert "Not completed" in md  # honest about missing sections
