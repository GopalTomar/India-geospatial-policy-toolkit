"""Shared text cleanup for exported policy-draft sections."""
import re


def _strip_leading_title(title, body):
    """Remove a redundant leading line that just repeats the section title
    (e.g. '**Objectives**' or 'Preamble & Vision:') before the real content."""
    lines = str(body).splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines:
        first = re.sub(r"[*_:#]", "", lines[0]).strip().lower()
        if first == str(title).strip().lower():
            lines = lines[1:]
            while lines and not lines[0].strip():
                lines.pop(0)
    return "\n".join(lines).strip()


def clean_md(title, body):
    """For Markdown output: drop the duplicate title, keep inline formatting."""
    return _strip_leading_title(title, body)


def clean_plain(title, body):
    """For PDF/DOCX output: drop duplicate title and strip markdown markers."""
    t = _strip_leading_title(title, body)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"(?m)^\s*\*\s+", "- ", t)   # markdown bullets -> dashes
    t = re.sub(r"(?m)^\s*#+\s*", "", t)      # stray markdown headers
    return t.strip()


def section_kind(sec):
    """Human-readable provenance marker for a draft section."""
    return "AI-generated" if sec.get("ai_generated") else "framework template"


DISCLAIMER = (
    "Readiness scores are a SELF-ASSESSMENT entered by the named author, not an "
    "independent audit or an official Government of India rating. They reflect one "
    "respondent's view on the assessment date and should be validated with the "
    "relevant departments before use in decisions."
)
