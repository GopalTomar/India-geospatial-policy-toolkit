"""Sign-in flow with an email budget: per address, at most one code every 60 s
and five per hour (keeps Brevo's free 300 emails/day safe). Only a hash of the
address is stored for throttling."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select

from core import auth
from core.database import session_scope
from core.models import OtpRequest, utcnow

MIN_INTERVAL = timedelta(seconds=60)
HOURLY_LIMIT = 5


class ThrottleError(auth.AuthError):
    pass


def email_hash(email: str) -> str:
    return hashlib.sha256(("otp-throttle:" + email.lower()).encode()).hexdigest()


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=utcnow().tzinfo)


def check_throttle(email: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    h = email_hash(email)
    with session_scope() as s:
        last = s.scalar(select(func.max(OtpRequest.requested_at)).where(OtpRequest.email_hash == h))
        count = s.scalar(select(func.count()).select_from(OtpRequest).where(
            OtpRequest.email_hash == h, OtpRequest.requested_at > now - timedelta(hours=1)))
    if last is not None and now - _aware(last) < MIN_INTERVAL:
        wait = int((MIN_INTERVAL - (now - _aware(last))).total_seconds()) + 1
        raise ThrottleError(f"A code was sent recently. You can request another in {wait} s.")
    if count >= HOURLY_LIMIT:
        raise ThrottleError("Too many codes requested for this address. Try again in an hour.")


def request_code(email: str, provider: auth.AuthProvider, now: datetime | None = None) -> str:
    email = auth.normalise_email(email)
    now = now or utcnow()
    check_throttle(email, now)
    with session_scope() as s:
        s.execute(delete(OtpRequest).where(OtpRequest.requested_at < now - timedelta(days=1)))
        s.add(OtpRequest(email_hash=email_hash(email), requested_at=now))
    provider.send_code(email)
    return email


def verify_code(email: str, code: str, provider: auth.AuthProvider) -> auth.AuthSession:
    email = auth.normalise_email(email)
    code = (code or "").strip()
    if not auth.CODE_RE.match(code):
        raise auth.AuthError("Enter the 6-digit code from the email.")
    return provider.verify_code(email, code)
