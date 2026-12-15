"""Optional Groq LLM (server-side key only). Without a key, callers use templates.

Interim module (WS-A): no user-pasted keys; the model comes from GROQ_MODEL.
WS-N replaces this with services/llm.py (budgets, cache, fact check).
"""
import config

_SYSTEM_GROUNDED = (
    "You are a geospatial policy assistant. Answer ONLY from the provided framework "
    "context. If the context does not contain the answer, reply exactly: "
    "'Data not available in the framework.' Never invent state-specific facts, "
    "budgets, dates, or institution names."
)


def available():
    return config.get_settings().llm_enabled


def _client():
    settings = config.get_settings()
    if not settings.groq_api_key:
        return None
    try:
        from groq import Groq

        return Groq(api_key=settings.groq_api_key, timeout=30)
    except Exception:
        return None


def _chat(system, user):
    client = _client()
    if client is None:
        return None
    settings = config.get_settings()
    for model in (settings.groq_model, settings.groq_fallback_model):
        if not model:
            continue
        try:
            r = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
            )
            return (r.choices[0].message.content or "").strip() or None
        except Exception:
            continue
    return None


def synthesize_grounded(query, context):
    """Grounded synthesis, or None so the caller uses the excerpt fallback."""
    if not available():
        return None
    return _chat(_SYSTEM_GROUNDED, f"Context:\n{context}\n\nQuestion: {query}")


def synthesize_policy(prompt):
    """v1 drafter hook; returns None (template text) until WS-N polish replaces it."""
    return None
