"""PDF writer (reportlab). Footnotes are printed as numbered notes at the end."""
from __future__ import annotations

import io
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)
from reportlab.platypus import Table as RLTable

from exporters.model import PLACEHOLDER_RE, Bullets, Document, Heading, Para, Table

# Standard PDF fonts use WinAnsi (cp1252); map the few characters outside it.
_MAP = {"\u2192": "->", "\u2265": ">=", "\u2264": "<=", "\u2713": "yes", "\u2248": "~",
        "\u20b9": "Rs."}


def _safe(text: str) -> str:
    text = "".join(_MAP.get(ch, ch) for ch in text or "")
    return text.encode("cp1252", errors="replace").decode("cp1252")


def _markup(text: str) -> str:
    out, pos = [], 0
    text = _safe(text)
    for m in PLACEHOLDER_RE.finditer(text):
        out.append(escape(text[pos:m.start()]))
        out.append(f'<font backColor="#D9D9D9"><b>{escape(m.group(0))}</b></font>')
        pos = m.end()
    out.append(escape(text[pos:]))
    return "".join(out)


def render(doc: Document, generated_at: datetime | None = None) -> bytes:
    rl_config.invariant = 1  # reproducible bytes (no random document id / creation date)
    buf = io.BytesIO()
    size = landscape(A4) if doc.landscape else A4
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9.5, leading=12.5)
    small = ParagraphStyle("small", parent=body, fontSize=7.5, leading=9.5)
    caption = ParagraphStyle("caption", parent=body, fontSize=8, textColor=colors.grey)
    label = ParagraphStyle("label", parent=body, textColor=colors.HexColor("#9C0006"),
                           fontName="Helvetica-Bold")
    note = ParagraphStyle("note", parent=body, fontName="Helvetica-Oblique")
    hstyles = {1: styles["Heading2"], 2: styles["Heading3"], 3: styles["Heading4"]}
    story = [Paragraph(_markup(doc.title), styles["Title"]), Paragraph(_markup(doc.label), label)]
    if doc.header_note:
        story.append(Paragraph(_markup(doc.header_note), label))
    notes: list[str] = []
    width = size[0] - 30 * mm
    for b in doc.blocks:
        if isinstance(b, Heading):
            story.append(Paragraph(_markup(b.text), hstyles.get(b.level, styles["Heading4"])))
        elif isinstance(b, Para):
            refs = ""
            for f in b.footnotes:
                notes.append(f)
                refs += f"<super>{len(notes)}</super>"
            num = f"<b>{escape(b.number)}</b>&nbsp;&nbsp;" if b.number else ""
            st = {"caption": caption, "note": note, "warning": label, "label": label}.get(
                b.style, body)
            story.append(Paragraph(num + _markup(b.text) + refs, st))
        elif isinstance(b, Bullets):
            story.append(ListFlowable([ListItem(Paragraph(_markup(i), body)) for i in b.items],
                                      bulletType="bullet"))
        elif isinstance(b, Table):
            data = [[Paragraph(f"<b>{_markup(c)}</b>", small) for c in b.columns]]
            data += [[Paragraph(_markup(v), small) for v in r] for r in b.rows]
            w = b.widths or [1] * len(b.columns)
            col = [width * x / sum(w) for x in w]
            t = RLTable(data, colWidths=col, repeatRows=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 3),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
            story += [t, Spacer(1, 4 * mm)]
    if notes:
        story.append(Paragraph("Notes", hstyles[1]))
        story += [Paragraph(f"{i}. {_markup(n)}", small) for i, n in enumerate(notes, 1)]

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(colors.HexColor("#9C0006"))
        top = size[1] - 10 * mm
        canvas.drawString(15 * mm, top, _safe(doc.label + ("  ·  " + doc.header_note
                                                          if doc.header_note else "")))
        canvas.setFillColor(colors.grey)
        canvas.setFont("Helvetica", 7.5)
        canvas.drawRightString(size[0] - 15 * mm, 8 * mm, _safe(f"{doc.title} — page {d.page}"))
        canvas.restoreState()

    SimpleDocTemplate(buf, pagesize=size, leftMargin=15 * mm, rightMargin=15 * mm,
                      topMargin=16 * mm, bottomMargin=14 * mm, title=_safe(doc.title),
                      author="State Geospatial Policy Toolkit", subject=_safe(doc.label)
                      ).build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
