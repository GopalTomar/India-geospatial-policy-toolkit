"""Format-neutral document model shared by the DOCX, PDF, Markdown and XLSX writers."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PLACEHOLDER_RE = re.compile(r"\[(?:DATA|RESOLUTION) REQUIRED:[^\]]*\]")


@dataclass
class Heading:
    level: int
    text: str


@dataclass
class Para:
    text: str
    number: str | None = None
    footnotes: list[str] = field(default_factory=list)   # note texts, in reference order
    style: str = "body"            # body | caption | label | note | warning


@dataclass
class Bullets:
    items: list[str]


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    widths: list[float] | None = None    # relative widths


@dataclass
class Document:
    title: str
    label: str
    blocks: list = field(default_factory=list)
    header_note: str | None = None       # e.g. "DRAFT – contains unverified items"
    landscape: bool = False

    def add(self, block):
        self.blocks.append(block)
        return block

    def text(self) -> str:
        out = [self.label, self.title, self.header_note or ""]
        for b in self.blocks:
            if isinstance(b, Heading):
                out.append(b.text)
            elif isinstance(b, Para):
                out.append(((b.number + " ") if b.number else "") + b.text)
                out += b.footnotes
            elif isinstance(b, Bullets):
                out += b.items
            elif isinstance(b, Table):
                out.append(" | ".join(b.columns))
                out += [" | ".join(r) for r in b.rows]
        return "\n".join(out)


@dataclass
class Sheet:
    name: str
    columns: list[str]
    rows: list[list]
    note: str | None = None


@dataclass
class Workbook:
    title: str
    label: str
    sheets: list[Sheet]
    note: str | None = None

    def text(self) -> str:
        out = [self.label, self.title, self.note or ""]
        for s in self.sheets:
            out += [s.name, s.note or "", " | ".join(s.columns)]
            out += [" | ".join("" if v is None else str(v) for v in r) for r in s.rows]
        return "\n".join(out)


def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "; ".join(str(x) for x in v)
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return str(v)


def workbook_as_document(wb: Workbook) -> Document:
    """PDF rendering of a workbook: one titled table per sheet."""
    doc = Document(wb.title, wb.label, landscape=True)
    if wb.note:
        doc.add(Para(wb.note, style="note"))
    for s in wb.sheets:
        doc.add(Heading(1, s.name))
        if s.note:
            doc.add(Para(s.note, style="note"))
        if s.rows:
            doc.add(Table(s.columns, [[cell(v) for v in r] for r in s.rows]))
        else:
            doc.add(Para("No entries.", style="caption"))
    return doc


def fixed_zip(data: bytes, when) -> bytes:
    """Rewrite an OOXML zip with fixed entry timestamps so the same input gives the same bytes."""
    import io
    import zipfile
    stamp = (1980, 1, 1, 0, 0, 0) if when is None else when.timetuple()[:6]
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            new = zipfile.ZipInfo(info.filename, date_time=stamp)
            new.compress_type = zipfile.ZIP_DEFLATED
            new.external_attr = info.external_attr
            body = src.read(info.filename)
            if info.filename == "docProps/core.xml" and when is not None:
                # openpyxl stamps "modified" with the save time; use the injected time
                iso = when.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
                body = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(<)",
                              rb"\g<1>" + iso + rb"\g<2>", body)
            z.writestr(new, body)
    return out.getvalue()
