"""Safe rendering helpers for user-derived text in Streamlit markdown."""
from __future__ import annotations

import re

_MD = re.compile(r"([\\`*_{}\[\]()#+\-!|<>~])")


def md(text: str | None) -> str:
    """Escape Markdown so that answer text is shown literally (no links, no formatting)."""
    return _MD.sub(r"\\\1", text or "")
