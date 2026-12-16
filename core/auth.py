"""Sign-in with email + 6-digit one-time code (Supabase Auth), plus a local-only
development bypass. Tokens are returned to the caller, which keeps them only in
``st.session_state``; nothing is persisted or logged.

API verified against supabase 2.34.1: ``auth.sign_in_with_otp({"email", "options"})``,
``auth.verify_otp({"email", "token", "type": "email"})``, ``auth.refresh_session(token)``.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Protocol

import config

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
CODE_RE = re.compile(r"^\d{6}$")

# Fictional local-development identities (reserved example.org domain).
DEV_USERS = {
    "admin@example.org": "dev-admin",
    "analyst@example.org": "dev-analyst",
    "rep.tl@example.org": "dev-rep-tl",
    "reviewer.tl@example.org": "dev-reviewer-tl",
    "viewer.tl@example.org": "dev-viewer-tl",
}


class AuthError(Exception):
    """User-facing, scrubbed authentication error."""


@dataclass(frozen=True)
class AuthSession:
    user_id: str
    email: str
    access_token: str | None
    refresh_token: str | None
    expires_at: int | None  # epoch seconds
    dev: bool = False

    def __repr__(self):  # never print tokens
        return f"AuthSession(user_id={self.user_id!r}, dev={self.dev})"


def normalise_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 320:
        raise AuthError("Enter a valid email address.")
    return email


class AuthProvider(Protocol):
    def send_code(self, email: str) -> None: ...
    def verify_code(self, email: str, code: str) -> AuthSession: ...
    def refresh(self, session: AuthSession) -> AuthSession: ...
    def sign_out(self, session: AuthSession) -> None: ...


class SupabaseAuthProvider:
    """Uses the anon (publishable) key server-side; never the service-role key."""

    def __init__(self, settings: config.Settings):
        if not settings.supabase_configured:
            raise AuthError("Sign-in is not configured.")
        self._url = settings.supabase_url
        self._key = settings.supabase_anon_key

    def _client(self):
        from supabase import ClientOptions, create_client

        return create_client(self._url, self._key,
                             ClientOptions(auto_refresh_token=False, persist_session=False))

    @staticmethod
    def _session(resp) -> AuthSession:
        sess, user = resp.session, resp.user
        if sess is None or user is None:
            raise AuthError("The code is invalid or has expired. Request a new code.")
        return AuthSession(user_id=str(user.id), email=(user.email or "").lower(),
                           access_token=sess.access_token, refresh_token=sess.refresh_token,
                           expires_at=sess.expires_at)

    def send_code(self, email: str) -> None:
        try:
            self._client().auth.sign_in_with_otp(
                {"email": email, "options": {"should_create_user": True}})
        except Exception as exc:
            raise AuthError("Could not send a sign-in code just now. Try again in a minute.") \
                from exc

    def verify_code(self, email: str, code: str) -> AuthSession:
        try:
            resp = self._client().auth.verify_otp({"email": email, "token": code, "type": "email"})
        except Exception as exc:
            raise AuthError("The code is invalid or has expired. Request a new code.") from exc
        return self._session(resp)

    def refresh(self, session: AuthSession) -> AuthSession:
        try:
            resp = self._client().auth.refresh_session(session.refresh_token)
        except Exception as exc:
            raise AuthError("Your session has ended. Please sign in again.") from exc
        return self._session(resp)

    def sign_out(self, session: AuthSession) -> None:
        try:
            client = self._client()
            client.auth.set_session(session.access_token, session.refresh_token)
            client.auth.sign_out()
        except Exception:  # noqa: BLE001 — the local session is cleared regardless
            logging.getLogger(__name__).info("Remote sign-out did not complete")


class DevBypassProvider:
    """APP_ENV=local + DEV_AUTH_BYPASS only: fictional users, no email sent."""

    def __init__(self, settings: config.Settings):
        if not settings.dev_bypass_active:
            raise AuthError("Development bypass is not allowed here.")

    def send_code(self, email: str) -> None:
        return None

    def verify_code(self, email: str, code: str) -> AuthSession:
        if email not in DEV_USERS:
            raise AuthError("Development bypass accepts only the listed example.org users.")
        return AuthSession(user_id=DEV_USERS[email], email=email, access_token=None,
                           refresh_token=None, expires_at=None, dev=True)

    def refresh(self, session: AuthSession) -> AuthSession:
        return session

    def sign_out(self, session: AuthSession) -> None:
        return None


def provider_for(settings: config.Settings) -> AuthProvider:
    if settings.dev_bypass_active:
        return DevBypassProvider(settings)
    return SupabaseAuthProvider(settings)


# ---------------------------------------------------------------------------
# Pure session-lifetime rules (tested without Streamlit)
# ---------------------------------------------------------------------------
REFRESH_MARGIN_SECONDS = 300


def needs_refresh(session: AuthSession, now: float | None = None) -> bool:
    if session.dev or session.expires_at is None:
        return False
    now = time.time() if now is None else now
    return session.expires_at - now <= REFRESH_MARGIN_SECONDS


def is_idle(last_activity: float | None, idle_minutes: int, now: float | None = None) -> bool:
    if last_activity is None:
        return False
    now = time.time() if now is None else now
    return (now - last_activity) > idle_minutes * 60
