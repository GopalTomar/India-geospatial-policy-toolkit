"""Fact check for AI output (Part 3 rule 5: the LLM never introduces facts).

Every number, date word, URL, capitalised multi-word name and legal or clause reference in
the output must already appear in the allowed source text (the template wording, or the
retrieved framework passages). Locked tokens (placeholders, quoted answers and evidence
attributions) must come through unchanged. Anything else is rejected and the template
text is kept.
"""
from __future__ import annotations

import re
from collections import Counter

from services import textguards

NUMBER_RE = re.compile(r"\d+(?:[.,:/-]\d+)*")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s)\]>\"”]+", re.IGNORECASE)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December", "Jan", "Feb", "Mar", "Apr", "Jun",
          "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec")
MONTH_RE = re.compile(r"\b(" + "|".join(MONTHS) + r")\b")
LEGAL_RE = re.compile(
    r"\b(Section|Sections|Sec\.|Article|Articles|Art\.|Rule|Rules|Clause|Clauses|Regulation|"
    r"Regulations|Schedule|Act|Acts|Ordinance|Notification|Order|Orders|Gazette|Bill|"
    r"Circular|Resolution|G\.\s?O\.|S\.\s?O\.|Para|Paragraph)\b")
_CAP = r"[A-Z][\w’'&.-]*"
_JOIN = r"(?:\s+(?:of|and|for|the|on|in|to|&)\s+|\s+)"
NAME_RE = re.compile(rf"{_CAP}(?:{_JOIN}{_CAP})+")
LOCKED_RE = re.compile(
    r"\[(?:DATA|RESOLUTION) REQUIRED:[^\]]*\]"          # placeholders
    r"|“[^”]*”"                                          # quoted answers and terms
    r"|\((?:according to|as reported by|as recorded in)[^()]*(?:\([^()]*\)[^()]*)*\)",
    re.IGNORECASE)
_SENTENCE_START = re.compile(r"(?:^|[.;:!?]\s+|\(\w\)\s+)$")


def locked_tokens(text: str) -> list[str]:
    return LOCKED_RE.findall(text or "")


def _names(text: str) -> list[tuple[str, bool]]:
    """Capitalised multi-word sequences, with a flag for 'starts a sentence'."""
    out = []
    for m in NAME_RE.finditer(text):
        out.append((m.group(0), bool(_SENTENCE_START.search(text[:m.start()]))))
    return out


def _name_known(name: str, sentence_start: bool, source: str) -> bool:
    if name in source:
        return True
    words = name.split()
    if sentence_start and len(words) >= 2:
        rest = " ".join(words[1:])
        # "Each State Government" at a sentence start: the first word is ordinary
        if words[0].lower() in source.lower() and (len(words) == 2 or rest in source):
            return True
    return False


def check(output: str, source: str, *, locked_from: str | None = None) -> list[str]:
    """Problems with `output` against the allowed `source` text. Empty list = accepted.

    locked_from: text whose locked tokens must appear unchanged in the output (the
    original paragraph for a polish); None skips that check (Copilot answers)."""
    problems: list[str] = []
    out = (output or "").strip()
    if not out:
        return ["empty output"]
    src_numbers = set(NUMBER_RE.findall(source))
    for n in NUMBER_RE.findall(out):
        if n not in src_numbers:
            problems.append(f"new number {n!r}")
    src_lower = source.lower()
    for u in URL_RE.findall(out):
        if u.rstrip(".,;").lower() not in src_lower:
            problems.append(f"new URL {u!r}")
    src_months = Counter(MONTH_RE.findall(source))
    for mth, k in Counter(MONTH_RE.findall(out)).items():
        if k > src_months.get(mth, 0):
            problems.append(f"new date word {mth!r}")
    src_legal = Counter(m.replace(" ", "") for m in LEGAL_RE.findall(source))
    for ref, k in Counter(m.replace(" ", "") for m in LEGAL_RE.findall(out)).items():
        if k > src_legal.get(ref, 0):
            problems.append(f"new legal or clause reference {ref!r}")
    for name, start in _names(out):
        if not _name_known(name, start, source):
            problems.append(f"new name {name!r}")
    if locked_from is not None:
        want = Counter(locked_tokens(locked_from))
        got = Counter(locked_tokens(out))
        for tok, k in want.items():
            if got.get(tok, 0) != k:
                problems.append(f"locked text changed or removed: {tok[:60]!r}")
        for tok in got:
            if tok not in want:
                problems.append(f"new locked-style text {tok[:60]!r}")
    for phrase in textguards.check(out):
        problems.append(f"operative wording {phrase!r}")
    if len(out) > 2 * max(len(locked_from or source), 40) and locked_from is not None:
        problems.append("output much longer than the input")
    # de-duplicate, keep order
    return list(dict.fromkeys(problems))
