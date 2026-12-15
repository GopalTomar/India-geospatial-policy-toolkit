"""One-click purpose confirmation at the start of each signed-in session."""
from __future__ import annotations

import logging

import streamlit as st

from services import users

_KEY = "session_purpose_confirmed"


def ensure(user, settings):
    """Return the Actor once this session's purpose is confirmed, else render the prompt."""
    if users.needs_privacy_acceptance(user, settings):
        from ui import privacy

        st.title("Updated privacy notice")
        st.markdown("The privacy notice has changed. Please read and accept version "
                    f"**{settings.privacy_notice_version}** to continue.")
        privacy.render_notice()
        if st.button("I have read and accept the privacy notice", type="primary"):
            users.accept_privacy(user.id, settings)
            st.rerun()
        return None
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
    except Exception:  # noqa: BLE001 — telemetry must never block the session
        logging.getLogger(__name__).warning("Could not start the session log")
        st.session_state["session_log_id"] = None
