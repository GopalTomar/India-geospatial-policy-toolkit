"""States/UTs available in the toolkit.

The 36 States/UTs come from the seed dataset. "Testland (fictional)" (code TL)
exists only when APP_ENV=local, for tests and the acceptance run; it is never
offered in production.
"""
from __future__ import annotations

import config
from core import data_loader

TESTLAND_CODE = "TL"
TESTLAND_NAME = "Testland (fictional)"
OTHER_CODE = "OTHER"
OTHER_NAME = "Takshashila / Other"


def available_states(settings: config.Settings | None = None) -> list[tuple[str, str]]:
    """(code, name) pairs, sorted by name; Testland appended in local mode only."""
    settings = settings or config.get_settings()
    df = data_loader.load_states()
    pairs = sorted(zip(df["state_code"], df["state_name"], strict=True), key=lambda p: p[1])
    if settings.is_local:
        pairs.append((TESTLAND_CODE, TESTLAND_NAME))
    return pairs


def state_name(code: str | None, settings: config.Settings | None = None) -> str | None:
    if code is None:
        return None
    if code == OTHER_CODE:
        return OTHER_NAME
    return dict(available_states(settings)).get(code)


def is_valid_state(code: str | None, settings: config.Settings | None = None) -> bool:
    return code is not None and code in dict(available_states(settings))
