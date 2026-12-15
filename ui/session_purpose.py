"""One-click purpose confirmation at the start of each signed-in session."""
from __future__ import annotations

import streamlit as st

from services import users

_KEY = "session_purpose_confirmed"


def ensure(user, settings):
    """Return the Actor once this session's purpose is confirmed, else render the prompt."""
    if st.session_state.get(_KEY):
        return users.actor_for(user, st.session_state.get("session_log_id"))
    st.title("Welcome back")
    st.markdown(f"Signed in as **{user.full_name}**. What are you using the toolkit for "
                "in this session?")
    idx = users.PURPOSES.index(user.purpose) if user.purpose in users.PURPOSES else 0
    purpose = st.radio("Purpose of this session", users.PURPOSES, index=idx)
    if st.button("Continue", type="primary"):
        st.session_state[_KEY] = purpose
        _start_session(user, purpose)
        st.rerun()
    return None


def _start_session(user, purpose):
    try:
        from services import telemetry

        sid = telemetry.start_session(user, purpose, telemetry.request_meta())
        st.session_state["session_log_id"] = sid
    except Exception:
        st.session_state["session_log_id"] = None
