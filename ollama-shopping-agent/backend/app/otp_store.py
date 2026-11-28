from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass
class PendingSignupEntry:
    username: str
    email: str
    password_hash: str
    otp_hash: str
    attempts: int
    expires_at: datetime


_PENDING_SIGNUPS: dict[str, PendingSignupEntry] = {}


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _purge_expired() -> None:
    now = _now_utc()
    expired_emails = [k for k, v in _PENDING_SIGNUPS.items() if v.expires_at < now]
    for k in expired_emails:
        del _PENDING_SIGNUPS[k]


def save_pending_signup(
    *,
    email: str,
    username: str,
    password_hash: str,
    otp_hash: str,
    ttl_seconds: int = 300,
) -> PendingSignupEntry:
    _purge_expired()
    norm_email = email.strip().lower()
    entry = PendingSignupEntry(
        username=username,
        email=norm_email,
        password_hash=password_hash,
        otp_hash=otp_hash,
        attempts=0,
        expires_at=_now_utc() + timedelta(seconds=ttl_seconds),
    )
    _PENDING_SIGNUPS[norm_email] = entry
    return entry


def get_pending_signup(email: str) -> PendingSignupEntry | None:
    _purge_expired()
    return _PENDING_SIGNUPS.get(email.strip().lower())


def delete_pending_signup(email: str) -> None:
    _PENDING_SIGNUPS.pop(email.strip().lower(), None)