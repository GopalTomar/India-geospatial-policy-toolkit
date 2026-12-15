"""DOCX writer: Word heading styles, numbered clauses, real footnotes, shaded placeholders.

python-docx (1.2) has no footnote API, so a footnotes part is added to the package and
referenced with w:footnoteReference runs.
"""
from __future__ import annotations

import io
from datetime import datetime

import docx
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_COLOR_INDEX
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Pt, RGBColor

from exporters.model import (
    PLACEHOLDER_RE,
    Bullets,
    Document,
    Heading,
    Para,
    Table,
    fixed_zip,
)

FOOTNOTES_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
GREY = RGBColor(0x59, 0x59, 0x59)
RED = RGBColor(0x9C, 0x00, 0x06)


class _Footnotes:
    def __init__(self):
        self.notes: list[str] = []

    def reference(self, paragraph, text: str) -> None:
        self.notes.append(text)
        n = len(self.notes)
        run = paragraph.add_run()
        rpr = OxmlElement("w:rPr")
        va = OxmlElement("w:vertAlign")
        va.set(qn("w:val"), "superscript")
        rpr.append(va)
        run._r.append(rpr)
        ref = OxmlElement("w:footnoteReference")
        ref.set(qn("w:id"), str(n))
        run._r.append(ref)

    def attach(self, document) -> None:
        root = parse_xml(
            f'<w:footnotes {nsdecls("w")}>'
            '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p>'
            '</w:footnote>'
            '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
            '<w:continuationSeparator/></w:r></w:p></w:footnote></w:footnotes>')
        for n, text in enumerate(self.notes, 1):
            fn = parse_xml(
                f'<w:footnote {nsdecls("w")} w:id="{n}"><w:p><w:pPr><w:spacing w:after="0"/>'
                '</w:pPr><w:r><w:rPr><w:vertAlign w:val="superscript"/><w:sz w:val="18"/>'
                '</w:rPr><w:footnoteRef/></w:r><w:r><w:rPr><w:sz w:val="18"/></w:rPr>'
                '<w:t xml:space="preserve"> </w:t></w:r></w:p></w:footnote>')
            fn.findall(qn("w:p"))[0].findall(qn("w:r"))[-1].find(qn("w:t")).text = " " + text
            root.append(fn)
        from lxml import etree
        blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        part = Part(PackURI("/word/footnotes.xml"), FOOTNOTES_CT, blob, document.part.package)
        document.part.relate_to(part, RT.FOOTNOTES)


def _add_text(paragraph, text: str) -> None:
    """Add text, shading [DATA REQUIRED …] and [RESOLUTION REQUIRED …] markers."""
    pos = 0
    for m in PLACEHOLDER_RE.finditer(text):
        if m.start() > pos:
            paragraph.add_run(text[pos:m.start()])
        r = paragraph.add_run(m.group(0))
        r.bold = True
        r.font.highlight_color = WD_COLOR_INDEX.GRAY_25
        pos = m.end()
    if pos < len(text):
        paragraph.add_run(text[pos:])


def _page_number(paragraph) -> None:
    run = paragraph.add_run()
    for tag, attr in (("w:fldChar", "begin"), ("w:instrText", None), ("w:fldChar", "end")):
        el = OxmlElement(tag)
        if attr:
            el.set(qn("w:fldCharType"), attr)
        else:
            el.set(qn("xml:space"), "preserve")
            el.text = "PAGE"
        run._r.append(el)


def render(doc: Document, generated_at: datetime | None = None) -> bytes:
    d = docx.Document()
    if generated_at is not None:
        d.core_properties.created = d.core_properties.modified = generated_at
    d.core_properties.title = doc.title
    d.core_properties.author = "State Geospatial Policy Toolkit"
    d.core_properties.comments = doc.label
    sec = d.sections[0]
    if doc.landscape:
        sec.orientation = WD_ORIENT.LANDSCAPE
        sec.page_width, sec.page_height = sec.page_height, sec.page_width
    head = sec.header.paragraphs[0]
    r = head.add_run(doc.label)
    r.bold = True
    r.font.color.rgb = RED
    if doc.header_note:
        r2 = head.add_run("  ·  " + doc.header_note)
        r2.font.color.rgb = RED
    foot = sec.footer.paragraphs[0]
    foot.add_run(f"{doc.title} — page ").font.size = Pt(8)
    _page_number(foot)
    d.add_paragraph(doc.title, style="Title")
    lab = d.add_paragraph()
    lr = lab.add_run(doc.label)
    lr.bold = True
    lr.font.color.rgb = RED
    notes = _Footnotes()
    for b in doc.blocks:
        if isinstance(b, Heading):
            d.add_heading(b.text, level=min(max(b.level, 1), 3))
        elif isinstance(b, Para):
            p = d.add_paragraph(style="Caption" if b.style == "caption" else None)
            if b.number:
                p.add_run(b.number + "  ").bold = True
            if b.style in ("note", "warning", "label"):
                run = p.add_run(b.text)
                run.italic = b.style == "note"
                run.bold = b.style in ("warning", "label")
                if b.style == "warning":
                    run.font.color.rgb = RED
            else:
                _add_text(p, b.text)
            for f in b.footnotes:
                notes.reference(p, f)
        elif isinstance(b, Bullets):
            for item in b.items:
                _add_text(d.add_paragraph(style="List Bullet"), item)
        elif isinstance(b, Table):
            t = d.add_table(rows=1, cols=len(b.columns))
            t.style = "Table Grid"
            for i, c in enumerate(b.columns):
                cellp = t.rows[0].cells[i].paragraphs[0]
                cellp.add_run(c).bold = True
            for row in b.rows:
                cells = t.add_row().cells
                for i, v in enumerate(row):
                    _add_text(cells[i].paragraphs[0], v)
                    for run in cells[i].paragraphs[0].runs:
                        run.font.size = Pt(8)
            d.add_paragraph()
    if notes.notes:
        notes.attach(d)
    buf = io.BytesIO()
    d.save(buf)
    return fixed_zip(buf.getvalue(), generated_at)
