"""DOCX export (optional). Returns bytes, or None if python-docx is unavailable."""
import io

from exporters import _textutil as T

DNA = "Data not available"


def _doc():
    try:
        from docx import Document
    except Exception:
        return None
    return Document()


def policy_to_docx(policy):
    doc = _doc()
    if doc is None:
        return None
    doc.add_heading(f"State Geospatial Policy — {policy['state_name']}", level=0)
    for i, sec in enumerate(policy["sections"], 1):
        doc.add_heading(f"{i}. {sec['title']} ({T.section_kind(sec)})", level=1)
        for para in T.clean_plain(sec["title"], sec["body"]).split("\n"):
            doc.add_paragraph(para)
    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()


def package_to_docx(pkg):
    doc = _doc()
    if doc is None:
        return None
    doc.add_heading("State Geospatial Policy Toolkit Package", level=0)
    doc.add_heading(pkg["state_name"], level=1)
    note = doc.add_paragraph()
    note.add_run("Note: ").bold = True
    note.add_run(T.DISCLAIMER)

    c = pkg["context"]
    doc.add_heading("1. State context summary", level=1)
    for k, v in [("Administrative type", c["administrative_type"]),
                 ("Geography type", c["geography_type"]), ("Economy type", c["economy_type"]),
                 ("Hazard profile", c["hazard_profile"]), ("Climate risk", c["climate_risk_profile"]),
                 ("Major industries", c["major_industries"]),
                 ("Recommended focus areas", ", ".join(c["focus_areas"]) or DNA)]:
        doc.add_paragraph(f"{k}: {v}")

    doc.add_heading("2. Readiness assessment (self-assessed)", level=1)
    r = pkg["readiness"]
    if r:
        band = pkg["gaps"].get("band") if pkg.get("gaps", {}).get("available") else ""
        band = f", {band}" if band else ""
        doc.add_paragraph(f"Tier: {r['tier']}{band} — composite {r['composite_score']}/100")
        doc.add_paragraph(f"Self-assessed by {r['created_by']} on {r['created_at'][:10]} "
                          "(self-assessment, not an independent audit).")
        for d, s in r["dimension_scores"].items():
            doc.add_paragraph(f"{d}: {s}/100", style="List Bullet")
    else:
        doc.add_paragraph("Not completed.")

    doc.add_heading("3. Gap analysis", level=1)
    g = pkg["gaps"]
    if g.get("available"):
        doc.add_paragraph(g["summary"])
        for cat, items in g["categories"].items():
            if items:
                doc.add_heading(f"{cat} gaps", level=2)
                for it in items:
                    doc.add_paragraph(it, style="List Bullet")
        if g.get("data_to_source"):
            doc.add_heading("Official statistics still to be sourced "
                            "(reference data, not capability gaps)", level=2)
            for d in g["data_to_source"]:
                doc.add_paragraph(d, style="List Bullet")
    else:
        doc.add_paragraph(f"Not completed — {g.get('reason', '')}")

    doc.add_heading("4. Policy draft", level=1)
    d = pkg["draft"]
    if d:
        for i, sec in enumerate(d["sections"], 1):
            doc.add_heading(f"4.{i} {sec['title']} ({T.section_kind(sec)})", level=2)
            for para in T.clean_plain(sec["title"], sec["body"]).split("\n"):
                doc.add_paragraph(para)
    else:
        doc.add_paragraph("Not generated yet.")

    doc.add_heading("5. Compliance review (self-assessed)", level=1)
    cm = pkg["compliance"]
    if cm:
        doc.add_paragraph(f"Compliance score: {cm['score']}/100 — {cm['summary']} "
                          "(self-assessed against the framework's legal components)")
        for r_ in cm["results"]:
            doc.add_paragraph(f"{r_['component']}: {r_['status']}", style="List Bullet")
    else:
        doc.add_paragraph("Not completed.")

    doc.add_heading("6. Implementation roadmap", level=1)
    rm = pkg["roadmap"]
    if rm:
        doc.add_paragraph(f"Capacity tier: {rm['tier']}")
        if rm.get("priority_actions"):
            doc.add_paragraph("Year 1 leads with the foundational priorities drawn from your "
                              "gap analysis (marked \u201cFoundational\u201d), ahead of the "
                              "phased ambitions.")
        for horizon, items in rm["horizons"].items():
            doc.add_heading(horizon, level=2)
            for it in items:
                doc.add_paragraph(it, style="List Bullet")
        if pkg.get("draft"):
            doc.add_paragraph("KPIs are listed in the policy draft (section 4.10).")
        else:
            doc.add_heading("KPIs", level=2)
            for k in rm["kpis"]:
                doc.add_paragraph(k, style="List Bullet")
    else:
        doc.add_paragraph("Not generated yet.")

    doc.add_heading("7. Best-practice references", level=1)
    for b in pkg["best_practices"]:
        doc.add_paragraph(f"{b['name']} — {b['summary']} Lesson: {b['lesson']}",
                          style="List Bullet")

    doc.add_heading("8. Next-step checklist", level=1)
    for label, done in pkg["checklist"]:
        doc.add_paragraph(f"[{'x' if done else ' '}] {label}", style="List Bullet")

    buf = io.BytesIO(); doc.save(buf); return buf.getvalue()