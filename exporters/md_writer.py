"""Markdown writer with footnotes ([^n])."""
from __future__ import annotations

from exporters.model import Bullets, Document, Heading, Para, Table


def _cell(v: str) -> str:
    return (v or "").replace("|", "\\|").replace("\n", " ")


def render(doc: Document) -> bytes:
    lines = [f"# {doc.title}", "", f"**{doc.label}**", ""]
    if doc.header_note:
        lines += [f"*{doc.header_note}*", ""]
    notes: list[str] = []
    for b in doc.blocks:
        if isinstance(b, Heading):
            lines += ["#" * min(b.level + 1, 6) + " " + b.text, ""]
        elif isinstance(b, Para):
            refs = ""
            for f in b.footnotes:
                notes.append(f)
                refs += f"[^{len(notes)}]"
            num = f"**{b.number}** " if b.number else ""
            text = f"*{b.text}*" if b.style in ("note", "caption") else b.text
            lines += [num + text + refs, ""]
        elif isinstance(b, Bullets):
            lines += [f"- {i}" for i in b.items] + [""]
        elif isinstance(b, Table):
            lines.append("| " + " | ".join(_cell(c) for c in b.columns) + " |")
            lines.append("|" + "---|" * len(b.columns))
            lines += ["| " + " | ".join(_cell(v) for v in r) + " |" for r in b.rows]
            lines.append("")
    lines += [f"[^{i}]: {n}" for i, n in enumerate(notes, 1)]
    return ("\n".join(lines).rstrip() + "\n").encode("utf-8")
