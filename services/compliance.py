"""Legal/regulatory compliance evaluation over the 5 framework legal components."""
from core import framework_content


def evaluate(checks):
    """
    checks: {component_name: bool}. Returns per-component status + a 0-100 score
    + prioritised gaps. Missing answers count as 'Not in place'.
    """
    components = [c for c, _ in framework_content.LEGAL_COMPONENTS]
    results, gaps, met = [], [], 0
    for name, desc in framework_content.LEGAL_COMPONENTS:
        ok = bool(checks.get(name, False))
        met += 1 if ok else 0
        results.append({"component": name, "description": desc,
                        "status": "In place" if ok else "Not in place"})
        if not ok:
            gaps.append(name)
    score = round(100.0 * met / len(components), 1)
    return {"score": score, "results": results, "gaps": gaps,
            "summary": f"{met}/{len(components)} legal components in place"}
