"""Sign-in gate: email code → onboarding → admin approval → workspace.

Supabase tokens live only in ``st.session_state``; a browser refresh starts a new
Streamlit session, so the user signs in again (documented in the user guide).
"""
from __future__ import annotations

import logging
import time

import streamlit as st

import config
from core import auth
from services import authz, login, states, users

_AUTH = "auth_session"
_LAST = "auth_last_activity"
_EMAIL = "auth_pending_email"


def _provider(settings):
    return auth.provider_for(settings)


def current_session() -> auth.AuthSession | None:
    return st.session_state.get(_AUTH)


def sign_out(reason: str = "logout") -> None:
    sess = st.session_state.get(_AUTH)
    if sess is not None:
        try:
            _provider(config.get_settings()).sign_out(sess)
        except auth.AuthError:
            pass
        try:
            from services import telemetry

            telemetry.end_session(st.session_state.get("session_log_id"), reason)
        except Exception:  # noqa: BLE001 — telemetry must never block sign-out
            logging.getLogger(__name__).warning("Could not close the session log")
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state["signed_out_reason"] = reason


def _keep_alive(settings) -> auth.AuthSession | None:
    sess = st.session_state.get(_AUTH)
    if sess is None:
        return None
    if auth.is_idle(st.session_state.get(_LAST), settings.session_idle_minutes):
        sign_out("idle")
        return None
    if auth.needs_refresh(sess):
        try:
            sess = _provider(settings).refresh(sess)
            st.session_state[_AUTH] = sess
        except auth.AuthError:
            sign_out("expired")
            return None
    st.session_state[_LAST] = time.time()
    return sess


def _sign_in_screen(settings) -> None:
    st.title("State Geospatial Policy Toolkit")
    reason = st.session_state.pop("signed_out_reason", None)
    if reason == "idle":
        st.info(f"You were signed out after {settings.session_idle_minutes} minutes without "
                "activity. Please sign in again.")
    elif reason == "expired":
        st.info("Your session ended. Please sign in again.")
    st.markdown("Sign in with your official email address. We will email you a 6-digit "
                "one-time code — no password is needed.")

    if settings.dev_bypass_active:
        st.warning("Development bypass: choose a fictional example.org user. No email is sent.")
        email = st.selectbox("Development user", list(auth.DEV_USERS))
        if st.button("Sign in (development)", type="primary"):
            _complete(auth.DevBypassProvider(settings).verify_code(email, "000000"))
        return

    if not settings.supabase_configured:
        st.error("Sign-in is not configured for this deployment.")
        return

    provider = _provider(settings)
    pending = st.session_state.get(_EMAIL)
    if not pending:
        with st.form("request_code"):
            email = st.text_input("Email address", autocomplete="email")
            if st.form_submit_button("Email me a sign-in code", type="primary"):
                try:
                    st.session_state[_EMAIL] = login.request_code(email, provider)
                    st.rerun()
                except auth.AuthError as exc:
                    st.error(str(exc))
        return

    st.success(f"We sent a 6-digit code to {pending}. It expires after a short time.")
    with st.form("verify_code"):
        code = st.text_input("6-digit code", max_chars=6)
        if st.form_submit_button("Sign in", type="primary"):
            try:
                _complete(login.verify_code(pending, code, provider))
            except auth.AuthError as exc:
                st.error(str(exc))
    c1, c2 = st.columns(2)
    if c1.button("Send a new code"):
        try:
            login.request_code(pending, provider)
            st.info("A new code has been sent.")
        except auth.AuthError as exc:
            st.error(str(exc))
    if c2.button("Use a different email"):
        st.session_state.pop(_EMAIL, None)
        st.rerun()


def _complete(sess: auth.AuthSession) -> None:
    st.session_state[_AUTH] = sess
    st.session_state[_LAST] = time.time()
    st.session_state.pop(_EMAIL, None)
    st.rerun()


def _onboarding(sess: auth.AuthSession, settings) -> None:
    from ui import privacy

    st.title("Request access")
    st.markdown("Tell us who you are and why you need the toolkit. An administrator "
                "approves each account before any workspace is available.")
    with st.expander("Privacy notice (please read)", expanded=False):
        privacy.render_notice()
    options = states.available_states(settings) + [(states.OTHER_CODE, states.OTHER_NAME)]
    with st.form("onboarding"):
        full_name = st.text_input("Full name")
        designation = st.text_input("Designation")
        organisation = st.text_input("Organisation")
        department = st.text_input("Department (optional)")
        state = st.selectbox("State/UT", options, format_func=lambda p: p[1])
        st.text_input("Email (from your sign-in)", value=sess.email, disabled=True)
        purpose = st.selectbox("Purpose of use", users.PURPOSES)
        purpose_other = st.text_input("If 'Other', describe the purpose")
        role = st.selectbox("Role requested", users.REQUESTABLE_ROLES,
                            format_func=lambda r: users.ROLE_LABELS[r])
        accepted = st.checkbox("I have read the privacy notice and accept it "
                               f"(version {settings.privacy_notice_version or 'local draft'}).")
        if st.form_submit_button("Submit request", type="primary"):
            form = users.OnboardingForm(full_name, designation, organisation, department,
                                        state[0], purpose, purpose_other, role, accepted)
            try:
                user = users.submit_onboarding(sess.user_id, sess.email, form, settings)
            except users.ValidationError as exc:
                st.error(str(exc))
                return
            _log(user, "onboarding_submitted")
            st.rerun()


def _log(user, event, **kw):
    try:
        from services import telemetry

        telemetry.log_event(users.actor_for(user), event, **kw)
    except Exception:  # noqa: BLE001 — telemetry must never block sign-in
        logging.getLogger(__name__).warning("Could not record a sign-in event")


_STATUS_TEXT = {
    "pending": ("info", "Thank you — your access request has been received. An administrator "
                        "must approve it before you can use the toolkit. You do not need to "
                        "register again: sign in with this email once you are approved."),
    "rejected": ("warning", "Your access request was not approved. Contact the toolkit "
                            "administrator if you think this is a mistake."),
    "suspended": ("warning", "Your account is suspended. An administrator must reactivate it "
                             "before you can use the toolkit. Your account, role and work are "
                             "kept: once it is reactivated, sign in again with this email — "
                             "there is no need to register again."),
    "closed": ("warning", "This account's personal data was deleted on request, so it can no "
                          "longer be used. Contact the toolkit administrator."),
}


def _status_screen(gate: str) -> None:
    st.title("State Geospatial Policy Toolkit")
    kind, text = _STATUS_TEXT.get(gate, _STATUS_TEXT["pending"])
    getattr(st, kind)(text)
    if st.button("Sign out"):
        sign_out()
        st.rerun()


def require_actor(settings: config.Settings) -> authz.Actor | None:
    """Return the approved actor, or render the appropriate screen and return None."""
    sess = _keep_alive(settings)
    if sess is None:
        _sign_in_screen(settings)
        return None
    # Re-read the account on every page load, so a suspension, role change or State/UT
    # change by an administrator applies at the user's next interaction.
    user = users.resolve_user(sess.user_id, sess.email)
    if user is not None:
        user = users.apply_admin_bootstrap(user, settings)
    gate = users.gate_for(user)
    if gate == "onboarding":
        _onboarding(sess, settings)
        return None
    if gate != "approved":
        st.session_state.pop("_actor", None)
        _status_screen(gate)
        return None
    from ui import session_purpose

    return session_purpose.ensure(user, settings)


def sidebar_account(actor: authz.Actor) -> None:
    user = users.get_user(actor.user_id)
    name = user.full_name if user else actor.user_id
    role = users.ROLE_LABELS.get(actor.role, actor.role)
    scope = "all States/UTs" if authz.ALL_STATES in actor.state_codes else \
        ", ".join(states.state_name(c) or c for c in actor.state_codes) or "—"
    st.sidebar.markdown(f"**{name}**  \n{role} · {scope}")
    if st.sidebar.button("Sign out", key="logout"):
        sign_out()
        st.rerun()
