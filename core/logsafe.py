"""Keep secrets out of logs and out of error messages shown to users.

`install(settings)` adds a filter to the root logger's handlers that replaces configured
secret values (Supabase keys, Groq key, database password) and secret-shaped strings
(JWTs, Groq keys, passwords inside connection URLs) with "[redacted]".
`scrub(text)` applies the same rules to any string.
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

REDACTED = "[redacted]"

_PATTERNS = (
    re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),  # JWT
    re.compile(r"\bgsk_[A-Za-z0-9]{16,}"),                                      # Groq key
    re.compile(r"\bsb_(?:secret|publishable)_[A-Za-z0-9_-]{16,}"),              # Supabase keys
    re.compile(r"\bxkeysib-[A-Za-z0-9-]{16,}"),                                 # Brevo key
    re.compile(r"(?<=://)([^:/@\s]+):([^@\s]+)(?=@)"),                          # user:pass@
)

_values: list[str] = []


def _secret_values(settings) -> list[str]:
    vals = [settings.supabase_anon_key, settings.supabase_service_role_key,
            settings.groq_api_key]
    url = settings.database_url or ""
    if "://" in url:
        try:
            pw = urlsplit(url).password
        except ValueError:
            pw = None
        vals.append(pw)
    # very short values would redact ordinary words; real keys are long
    return sorted({v for v in vals if v and len(v) >= 8}, key=len, reverse=True)


def scrub(text: str) -> str:
    out = str(text)
    for v in _values:
        out = out.replace(v, REDACTED)
    for p in _PATTERNS:
        out = p.sub(lambda m: f"{m.group(1)}:{REDACTED}" if m.re.groups == 2 else REDACTED,
                    out)
    return out


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except (TypeError, ValueError):
            msg = str(record.msg)
        record.msg, record.args = scrub(msg), None
        if record.exc_info:
            import traceback
            record.exc_text = scrub("".join(traceback.format_exception(*record.exc_info)))
            record.exc_info = None
        return True


_FILTER = RedactingFilter()


def install(settings) -> None:
    """Register the secret values and attach the filter to every root handler."""
    _values[:] = _secret_values(settings)
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.WARNING)
    for h in root.handlers:
        if _FILTER not in h.filters:
            h.addFilter(_FILTER)
    for name in ("streamlit", "httpx", "sqlalchemy", "supabase", "groq"):
        lg = logging.getLogger(name)
        for h in lg.handlers:
            if _FILTER not in h.filters:
                h.addFilter(_FILTER)
