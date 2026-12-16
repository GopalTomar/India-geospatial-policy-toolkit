"""Text guards applied to every generated deliverable.

The toolkit formulates policy; it never drafts Government Orders or notifications
(confirmed decisions §2), and it never labels a draft as approved (brief Part 3.10).
"""
from __future__ import annotations

import re

OPERATIVE_PHRASES = (
    "it is hereby ordered",
    "hereby ordered",
    "hereby notified",
    "hereby constituted",
    "hereby designated",
    "hereby directed",
    "in exercise of the powers conferred",
    "g.o. no.",
    "g.o.no.",
    "g.o. ms. no",
    "g.o.ms.no",
    "g.o. (ms)",
    "government order no.",
)

# "FINAL DRAFT — not an approved policy" is the one permitted use of "approved policy".
_ALLOWED_LABEL = "not an approved policy"
FORBIDDEN_LABEL_PHRASES = ("approved policy", "final policy", "signed off", "signed-off",
                           "approved by the state")

DRAFT_LABEL = "DRAFT FOR REVIEW"
FINAL_LABEL = "FINAL DRAFT — not an approved policy"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").lower()


def operative_phrases(text: str) -> list[str]:
    t = _norm(text)
    return [p for p in OPERATIVE_PHRASES if p in t]


def forbidden_labels(text: str) -> list[str]:
    t = _norm(text).replace(_ALLOWED_LABEL, "")
    return [p for p in FORBIDDEN_LABEL_PHRASES if p in t]


def check(text: str) -> list[str]:
    """All problems found in a piece of generated text (empty list when clean)."""
    return [f"operative order phrase: {p!r}" for p in operative_phrases(text)] + \
        [f"forbidden label: {p!r}" for p in forbidden_labels(text)]


class GuardError(ValueError):
    pass


def require_clean(text: str, where: str = "text") -> None:
    problems = check(text)
    if problems:
        raise GuardError(f"{where}: " + "; ".join(problems))
