"""Groq LLM access (server-side key only), with the free-plan budget controls.

Used for two things only: polishing the wording of one policy section on request, and
Copilot answers grounded in retrieved framework passages. Never for scoring, gaps, legal
status, registers or KPIs. Every request is checked against the global daily budget, the
per-user daily cap, the per-minute throttle and a per-request token cap; accepted results
are cached by input hash. llm_calls records metadata only, never prompt or answer text.
The app is complete with this module switched off (no GROQ_API_KEY).
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

import config
from core.database import session_scope
from core.models import LlmCache, LlmCall, utcnow
from services import authz

PROMPT_VERSION = "1"
TIMEOUT_S = 30
MAX_RETRIES = 2
MAX_COMPLETION_TOKENS = 1500
CHARS_PER_TOKEN = 3.5          # conservative estimate for the token cap

MSG_UNAVAILABLE_TODAY = "AI polishing unavailable today — template text used"
MESSAGES = {
    "off": "AI polishing is switched off — template text used",
    "budget_global": MSG_UNAVAILABLE_TODAY,
    "budget_user": "You have used today's AI polishing allowance — template text used",
    "rpm": "AI polishing is busy; try again in a minute — template text used",
    "too_long": "This section is too long for AI polishing — template text used",
    "error": "AI polishing failed — template text used",
    "rejected": "The AI wording changed facts and was rejected — template text used",
}


class LlmUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(MESSAGES.get(reason, MESSAGES["error"]))
        self.reason = reason


@dataclass
class Completion:
    text: str
    model: str
    cached: bool
    input_hash: str


# ---------------------------------------------------------------------------
# Client (injectable for tests; tests never call Groq)
# ---------------------------------------------------------------------------
def _default_client():
    from groq import Groq
    key = config.get_settings().groq_api_key
    return Groq(api_key=key, timeout=TIMEOUT_S, max_retries=0)   # retries are ours


_client_factory: Callable[[], object] = _default_client
_sleep: Callable[[float], None] = time.sleep


def set_client_factory(factory: Callable[[], object] | None,
                       sleep: Callable[[float], None] | None = None) -> None:
    global _client_factory, _sleep
    _client_factory = factory or _default_client
    _sleep = sleep or time.sleep


def enabled() -> bool:
    return config.get_settings().llm_enabled


# ---------------------------------------------------------------------------
# Budget
# ---------------------------------------------------------------------------
def _day_start() -> datetime:
    now = utcnow()
    return datetime(now.year, now.month, now.day, tzinfo=UTC)


def usage(user_id: str | None) -> dict:
    """Counted Groq requests today (UTC day), for this user, and in the last minute."""
    with session_scope() as s:
        base = select(func.count()).select_from(LlmCall).where(LlmCall.counted.is_(True))
        day = s.scalar(base.where(LlmCall.at >= _day_start())) or 0
        mine = s.scalar(base.where(LlmCall.at >= _day_start(),
                                   LlmCall.user_id == user_id)) or 0 if user_id else 0
        minute = s.scalar(base.where(LlmCall.at >= utcnow() - timedelta(seconds=60))) or 0
    st = config.get_settings()
    return {"day": day, "user": mine, "minute": minute,
            "remaining_global": max(st.llm_daily_request_budget - day, 0),
            "remaining_user": max(st.llm_per_user_daily - mine, 0)}


def availability(user_id: str | None) -> str | None:
    """None if a request may be made now, else the reason it may not."""
    st = config.get_settings()
    if not st.llm_enabled:
        return "off"
    u = usage(user_id)
    if u["day"] >= st.llm_daily_request_budget:
        return "budget_global"
    if user_id and u["user"] >= st.llm_per_user_daily:
        return "budget_user"
    if u["minute"] >= st.llm_rpm:
        return "rpm"
    return None


def estimate_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / CHARS_PER_TOKEN) + 1


def input_hash(model: str, purpose: str, system: str, user: str) -> str:
    raw = json.dumps([PROMPT_VERSION, model, purpose, system, user], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _log(user_id, purpose, model, status, *, counted, h=None, usage_=None, ms=None,
         reason=None) -> None:
    with session_scope() as s:
        s.add(LlmCall(user_id=user_id, purpose=purpose[:16], model=model, status=status[:24],
                      counted=counted, input_hash=h, latency_ms=ms,
                      prompt_tokens=getattr(usage_, "prompt_tokens", None),
                      completion_tokens=getattr(usage_, "completion_tokens", None),
                      reason=(reason or "")[:300] or None))


def log_rejection(user_id, purpose, model, h, reason) -> None:
    """A completed request whose output failed the fact check (already counted)."""
    _log(user_id, purpose, model, "rejected", counted=False, h=h, reason=reason)


# ---------------------------------------------------------------------------
# Cache (accepted outputs only)
# ---------------------------------------------------------------------------
def cache_get(h: str) -> str | None:
    with session_scope() as s:
        row = s.get(LlmCache, h)
        if row is None:
            return None
        row.hits = (row.hits or 0) + 1
        return row.output


def cache_put(h: str, model: str, output: str) -> None:
    with session_scope() as s:
        if s.get(LlmCache, h) is None:
            s.add(LlmCache(input_hash=h, model=model, output=output))


# ---------------------------------------------------------------------------
# Request with retries
# ---------------------------------------------------------------------------
def _retry_after(exc) -> float | None:
    resp = getattr(exc, "response", None)
    value = resp.headers.get("retry-after") if resp is not None else None
    try:
        return min(max(float(value), 0.0), 20.0) if value is not None else None
    except ValueError:
        return None


def _status(exc) -> int | None:
    return getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None),
                                                         "status_code", None)


# purpose -> the permission an actor needs to spend budget on it
PURPOSE_ACTION = {"polish": "llm.polish", "copilot": "copilot.query"}


def complete(actor, purpose: str, system: str, user: str, *, json_mode: bool = False
             ) -> Completion:
    """One completion within the budget, or LlmUnavailable. Cached results cost nothing.

    The caller must fact-check the text and call cache_put only for accepted output."""
    authz.require(actor, PURPOSE_ACTION.get(purpose, "unknown"))
    st = config.get_settings()
    uid = getattr(actor, "user_id", None)
    if not st.llm_enabled:
        raise LlmUnavailable("off")
    models = [m for m in (st.groq_model, st.groq_fallback_model) if m]
    h = input_hash(models[0], purpose, system, user)
    cached = cache_get(h)
    if cached is not None:
        _log(uid, purpose, models[0], "cache_hit", counted=False, h=h)
        return Completion(cached, models[0], True, h)
    if estimate_tokens(system, user) + MAX_COMPLETION_TOKENS > st.llm_max_request_tokens:
        _log(uid, purpose, models[0], "too_long", counted=False, h=h)
        raise LlmUnavailable("too_long")
    last_reason = "error"
    for model in models:
        for attempt in range(MAX_RETRIES + 1):
            why = availability(uid)
            if why:
                _log(uid, purpose, model, why, counted=False, h=h)
                raise LlmUnavailable(why)
            t0 = time.monotonic()
            try:
                kwargs = {"model": model,
                          "messages": [{"role": "system", "content": system},
                                       {"role": "user", "content": user}],
                          "temperature": 0.5, "max_completion_tokens": MAX_COMPLETION_TOKENS,
                          "reasoning_effort": "low", "include_reasoning": False}
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}
                r = _client_factory().chat.completions.create(**kwargs)
            except Exception as exc:  # noqa: BLE001 - every SDK error becomes a fallback
                ms = int((time.monotonic() - t0) * 1000)
                code = _status(exc)
                _log(uid, purpose, model, f"http_{code}" if code else type(exc).__name__,
                     counted=True, h=h, ms=ms, reason=type(exc).__name__)
                retryable = code == 429 or (code is not None and code >= 500)
                if retryable and attempt < MAX_RETRIES:
                    _sleep(_retry_after(exc) or 2.0 * (attempt + 1))
                    continue
                last_reason = "error"
                break
            ms = int((time.monotonic() - t0) * 1000)
            text = (r.choices[0].message.content or "").strip()
            _log(uid, purpose, model, "ok", counted=True, h=h, usage_=getattr(r, "usage", None),
                 ms=ms)
            if not text:
                last_reason = "error"
                break
            return Completion(text, model, False, h)
    raise LlmUnavailable(last_reason)
