"""PDF export (optional). Returns bytes, or None if reportlab is unavailable."""
import io

from exporters import _textutil as T

DNA = "Data not available"


def _styles_doc():
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate
    except Exception:
        return None, None, None
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    return buf, doc, getSampleStyleSheet()


def _p(text, style):
    from reportlab.platypus import Paragraph
    safe = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(safe, style)


def _p_rich(prefix_html, text, style):
    """Paragraph where prefix_html (e.g. '<b>Note:</b> ') is real markup and the
    trailing text is escaped. Used so the disclaimer label renders bold in the PDF."""
    from reportlab.platypus import Paragraph
    safe = str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(prefix_html + safe, style)


def policy_to_pdf(policy):
    buf, doc, styles = _styles_doc()
    if doc is None:
        return None
    from reportlab.platypus import Spacer
    flow = [_p(f"State Geospatial Policy — {policy['state_name']}", styles["Title"]), Spacer(1, 12)]
    for i, sec in enumerate(policy["sections"], 1):
        flow.append(_p(f"{i}. {sec['title']} ({T.section_kind(sec)})", styles["Heading2"]))
        for para in T.clean_plain(sec["title"], sec["body"]).split("\n"):
            if para.strip():
                flow.append(_p(para, styles["BodyText"]))
        flow.append(Spacer(1, 8))
    doc.build(flow)
    return buf.getvalue()


def package_to_pdf(pkg):
    buf, doc, styles = _styles_doc()
    if doc is None:
        return None
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Spacer
    H1, H2, H3, BT = styles["Heading1"], styles["Heading2"], styles["Heading3"], styles["BodyText"]
    note_style = ParagraphStyle("note", parent=BT, backColor="#FBF3E6",
                                borderColor="#E0B470", borderWidth=0.6, borderPadding=6,
                                leftIndent=2, rightIndent=2)
    flow = [_p("State Geospatial Policy Toolkit Package", styles["Title"]),
            _p(pkg["state_name"], H2), Spacer(1, 6),
            _p_rich("<b>Note:</b> ", T.DISCLAIMER, note_style), Spacer(1, 10)]

    c = pkg["context"]
    flow.append(_p("1. State context summary", H1))
    for k, v in [("Administrative type", c["administrative_type"]),
                 ("Geography type", c["geography_type"]), ("Economy type", c["economy_type"]),
                 ("Hazard profile", c["hazard_profile"]), ("Climate risk", c["climate_risk_profile"]),
                 ("Major industries", c["major_industries"]),
                 ("Recommended focus areas", ", ".join(c["focus_areas"]) or DNA)]:
        flow.append(_p(f"{k}: {v}", BT))

    flow.append(_p("2. Readiness assessment (self-assessed)", H1))
    r = pkg["readiness"]
    if r:
        band = pkg["gaps"].get("band") if pkg.get("gaps", {}).get("available") else ""
        band = f", {band}" if band else ""
        flow.append(_p(f"Tier: {r['tier']}{band} — composite {r['composite_score']}/100", BT))
        flow.append(_p(f"Self-assessed by {r['created_by']} on {r['created_at'][:10]} "
                       "(self-assessment, not an independent audit).", BT))
        for d, s in r["dimension_scores"].items():
            flow.append(_p(f"• {d}: {s}/100", BT))
    else:
        flow.append(_p("Not completed.", BT))

    flow.append(_p("3. Gap analysis", H1))
    g = pkg["gaps"]
    if g.get("available"):
        flow.append(_p(g["summary"], BT))
        for cat, items in g["categories"].items():
            if items:
                flow.append(_p(f"{cat} gaps", H3))
                for it in items:
                    flow.append(_p(f"• {it}", BT))
        if g.get("data_to_source"):
            flow.append(_p("Official statistics still to be sourced "
                           "(reference data, not capability gaps)", H3))
            for d in g["data_to_source"]:
                flow.append(_p(f"• {d}", BT))
    else:
        flow.append(_p(f"Not completed — {g.get('reason', '')}", BT))

    flow.append(_p("4. Policy draft", H1))
    d = pkg["draft"]
    if d:
        for i, sec in enumerate(d["sections"], 1):
            flow.append(_p(f"4.{i} {sec['title']} ({T.section_kind(sec)})", H3))
            for para in T.clean_plain(sec["title"], sec["body"]).split("\n"):
                if para.strip():
                    flow.append(_p(para, BT))
    else:
        flow.append(_p("Not generated yet.", BT))

    flow.append(_p("5. Compliance review (self-assessed)", H1))
    cm = pkg["compliance"]
    if cm:
        flow.append(_p(f"Compliance score: {cm['score']}/100 — {cm['summary']} "
                       "(self-assessed against the framework's legal components)", BT))
        for r_ in cm["results"]:
            flow.append(_p(f"• {r_['component']}: {r_['status']}", BT))
    else:
        flow.append(_p("Not completed.", BT))

    flow.append(_p("6. Implementation roadmap", H1))
    rm = pkg["roadmap"]
    if rm:
        flow.append(_p(f"Capacity tier: {rm['tier']}", BT))
        if rm.get("priority_actions"):
            flow.append(_p("Year 1 leads with the foundational priorities drawn from your "
                           "gap analysis (marked \u201cFoundational\u201d), ahead of the "
                           "phased ambitions.", BT))
        for horizon, items in rm["horizons"].items():
            flow.append(_p(horizon, H3))
            for it in items:
                flow.append(_p(f"• {it}", BT))
        if pkg.get("draft"):
            flow.append(_p("KPIs are listed in the policy draft (section 4.10).", BT))
        else:
            flow.append(_p("KPIs", H3))
            for k in rm["kpis"]:
                flow.append(_p(f"• {k}", BT))
    else:
        flow.append(_p("Not generated yet.", BT))

    flow.append(_p("7. Best-practice references", H1))
    for b in pkg["best_practices"]:
        flow.append(_p(f"• {b['name']} — {b['summary']} Lesson: {b['lesson']}", BT))

    flow.append(_p("8. Next-step checklist", H1))
    for label, done in pkg["checklist"]:
        flow.append(_p(f"[{'x' if done else ' '}] {label}", BT))

    doc.build(flow)
    return buf.getvalue()