"""XLSX writer (openpyxl). Each sheet: a label row, an optional note row, then the table."""
from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook as XLWorkbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from exporters.model import Workbook, cell, fixed_zip

REQUIRED = ("status", "confidence", "source_id")


def render(wb: Workbook, generated_at: datetime | None = None) -> bytes:
    x = XLWorkbook()
    x.remove(x.active)
    if generated_at is not None:
        x.properties.created = x.properties.modified = generated_at.replace(tzinfo=None)
    x.properties.title = wb.title
    x.properties.creator = "State Geospatial Policy Toolkit"
    for s in wb.sheets:
        missing = [c for c in REQUIRED if s.columns.count(c) != 1]
        if missing:
            raise ValueError(f"Sheet {s.name}: every row needs {', '.join(missing)}")
        ws = x.create_sheet(s.name[:31])
        ws.append([f"{wb.title} — {wb.label}"])
        ws["A1"].font = Font(bold=True, color="9C0006")
        notes = [n for n in (wb.note, s.note) if n]
        ws.append([" ".join(notes)] if notes else [""])
        ws["A2"].font = Font(italic=True)
        ws.append(s.columns)
        for c in ws[3]:
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="EEEEEE")
        for r in s.rows:
            ws.append([cell(v) if not isinstance(v, (int, float)) or isinstance(v, bool)
                       else v for v in r])
        ws.freeze_panes = "A4"
        for i, col in enumerate(s.columns, 1):
            longest = max([len(str(col))] + [len(cell(r[i - 1])) for r in s.rows[:200]])
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 2), 60)
        for row in ws.iter_rows(min_row=4):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    x.save(buf)
    return fixed_zip(buf.getvalue(), generated_at)
