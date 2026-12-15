"""Canonical text of a package folder, for the golden Testland test.

Text (not bytes) is compared so that the test does not depend on the platform's zlib build;
byte-for-byte reproducibility on one machine is tested separately (test_deliverables).
"""
import io
import json
import re
import sys
import zipfile
from pathlib import Path


def text_of(name: str, data: bytes) -> str:
    if name.endswith(".md"):
        return data.decode("utf-8")
    if name.endswith(".json"):
        return json.dumps(json.loads(data), indent=1, sort_keys=True, ensure_ascii=False)
    if name.endswith(".docx"):
        import docx
        d = docx.Document(io.BytesIO(data))
        out = [p.text for p in d.paragraphs]
        for t in d.tables:
            out += [" | ".join(c.text for c in r.cells) for r in t.rows]
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if "word/footnotes.xml" in z.namelist():
                out += re.findall(r"<w:t[^>]*>([^<]*)</w:t>", z.read("word/footnotes.xml").decode())
        hdr = [p.text for s in d.sections for p in s.header.paragraphs]
        return "\n".join(hdr + out)
    if name.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        out = []
        for ws in wb.worksheets:
            out.append(f"## sheet {ws.title}")
            for row in ws.iter_rows(values_only=True):
                out.append(" | ".join("" if v is None else str(v) for v in row))
        return "\n".join(out)
    if name.endswith(".pdf"):
        import pypdf
        return f"(pdf, {len(pypdf.PdfReader(io.BytesIO(data)).pages)} pages)"
    if name == "MANIFEST.txt":
        # checksums depend on compressed bytes; keep the file list only
        return "\n".join(ln.split()[-1] if re.match(r"^[0-9a-f]{64}\s", ln) else ln
                         for ln in data.decode().splitlines())
    return f"({len(data)} bytes)"

def folder_text(folder: Path) -> str:
    parts = []
    for f in sorted(folder.iterdir(), key=lambda f: f.name.lower()):  # same order on every OS
        if f.suffix != ".zip":
            parts += [f"===== {f.name}", text_of(f.name, f.read_bytes())]
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    sys.stdout.write(folder_text(Path(sys.argv[1])))
