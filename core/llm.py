"""Optional Groq LLM. Without a key, callers fall back to framework-only output.

The key is resolved per request in this order:
  1. the key the current user typed into the in-app AI settings (session only), then
  2. a server-side GROQ_API_KEY from the environment / .env (if the operator set one).
The session key is never written to disk; it lives only for that browser session.
"""
import config

_SYSTEM_GROUNDED = (
    "You are a geospatial policy assistant. Answer ONLY from the provided framework "
    "context. If the context does not contain the answer, reply exactly: "
    "'Data not available in the framework.' Never invent state-specific facts, "
    "budgets, dates, or institution names."
)


def _session_get(key):
    """Read a value from Streamlit session state if we're inside a Streamlit run."""
    try:
        import streamlit as st
        return st.session_state.get(key)
    except Exception:
        return None


def _server_key():
    """Server-side key — used ONLY if the operator opted in via ALLOW_SERVER_API_KEY."""
    return config.GROQ_API_KEY if getattr(config, "ALLOW_SERVER_API_KEY", False) else ""


def active_key():
    """The Groq key to use right now: user's session key first, else server env key
    (server key honoured only when ALLOW_SERVER_API_KEY is set)."""
    return (_session_get("groq_api_key") or _server_key() or "").strip()


def active_model():
    return (_session_get("groq_model") or config.GROQ_MODEL or "").strip()


def key_source():
    """'session' (user-supplied), 'server' (operator opt-in), or 'none'."""
    if (_session_get("groq_api_key") or "").strip():
        return "session"
    if _server_key():
        return "server"
    return "none"


def available():
    return bool(active_key())


def _client():
    try:
        from groq import Groq
    except Exception:
        return None
    key = active_key()
    if not key:
        return None
    try:
        return Groq(api_key=key)
    except Exception:
        return None


def _chat(system, user, temperature=0.2):
    client = _client()
    if client is None:
        return None
    for model in (active_model(), config.GROQ_FALLBACK_MODEL):
        if not model:
            continue
        try:
            r = client.chat.completions.create(
                model=model,
                temperature=temperature,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
            )
            return r.choices[0].message.content.strip()
        except Exception:
            continue
    return None


def ping():
    """Validate the active key with a tiny call. Returns (ok: bool, message: str)."""
    if not active_key():
        return False, "No API key set — running in offline (framework-only) mode."
    client = _client()
    if client is None:
        return False, "Could not initialise the Groq client (is the 'groq' package installed?)."
    try:
        client.chat.completions.create(
            model=active_model() or config.GROQ_FALLBACK_MODEL,
            max_tokens=1,
            messages=[{"role": "user", "content": "ping"}],
        )
        return True, "Key works — AI synthesis is enabled."
    except Exception as e:
        return False, f"Key rejected or request failed: {type(e).__name__}."


def synthesize_grounded(query, context):
    """Return grounded synthesis, or None to signal the caller to use fallback."""
    if not available():
        return None
    return _chat(_SYSTEM_GROUNDED, f"Context:\n{context}\n\nQuestion: {query}")


def synthesize_policy(prompt):
    """Generate policy prose. None -> caller uses the template/excerpt fallback."""
    if not available():
        return None
    system = (
        "You are drafting a State Geospatial Policy from a framework template. "
        "Write in general enabling terms. Do NOT fabricate specific budgets, dates, "
        "institution names, or statistics that were not supplied."
    )
    return _chat(system, prompt, temperature=0.3)
