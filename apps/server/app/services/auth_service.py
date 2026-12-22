"""Authentication service: credential verification and refresh-session lifecycle.

Access is via short-lived JWTs; long-lived state lives in the ``sessions`` table keyed by a
hashed opaque refresh token. Refresh tokens are rotated on every use, so a stolen token is
invalidated as soon as the legitimate client refreshes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.config import get_settings
from app.core.security import (
    generate_refresh_token,
    hash_password,
    hash_token,
    needs_rehash,
    verify_password,
)
from app.models.user import Session, User


def authenticate(db: OrmSession, username: str, password: str) -> User | None:
    """Return the user when credentials are valid and the account is active, else None."""
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        # Hash a throwaway value so timing doesn't reveal whether the username exists.
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    if not user.is_active:
        return None

    # Transparently upgrade the stored hash if parameters have strengthened.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def create_session(
    db: OrmSession,
    user: User,
    *,
    remember_me: bool,
    user_agent: str | None,
    ip_address: str | None,
) -> tuple[Session, str]:
    """Create a persisted session and return it with the raw refresh token (shown once)."""
    settings = get_settings()
    raw_refresh = generate_refresh_token()
    ttl_days = settings.remember_me_ttl_days if remember_me else settings.refresh_token_ttl_days
    now = datetime.now(UTC)

    session = Session(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        user_agent=user_agent,
        ip_address=ip_address,
        remember_me=remember_me,
        expires_at=now + timedelta(days=ttl_days),
        last_seen_at=now,
    )
    db.add(session)
    user.last_login_at = now
    db.flush()
    return session, raw_refresh


def rotate_session(
    db: OrmSession, raw_refresh: str, *, ip_address: str | None
) -> tuple[Session, str, User] | None:
    """Validate a refresh token, rotate it, and return the session, new token and user."""
    session = db.scalar(
        select(Session).where(Session.refresh_token_hash == hash_token(raw_refresh))
    )
    if session is None or not session.is_active:
        return None

    user = session.user
    if user is None or not user.is_active:
        return None

    new_refresh = generate_refresh_token()
    session.refresh_token_hash = hash_token(new_refresh)
    session.last_seen_at = datetime.now(UTC)
    if ip_address:
        session.ip_address = ip_address
    db.flush()
    return session, new_refresh, user


def revoke_session(db: OrmSession, raw_refresh: str) -> None:
    """Revoke the session matching a refresh token, if any (used on logout)."""
    session = db.scalar(
        select(Session).where(Session.refresh_token_hash == hash_token(raw_refresh))
    )
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.flush()


def revoke_all_sessions(
    db: OrmSession, user_id: int, *, except_session_id: int | None = None
) -> int:
    """Revoke every active session for a user (e.g. after a password change). Returns count."""
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(Session).where(Session.user_id == user_id, Session.revoked_at.is_(None))
    ).all()
    revoked = 0
    for session in sessions:
        if except_session_id is not None and session.id == except_session_id:
            continue
        session.revoked_at = now
        revoked += 1
    db.flush()
    return revoked


# A pre-computed Argon2 hash of a random value, used to equalize timing for unknown users.
_DUMMY_HASH = hash_password("meshshare-timing-equalizer")
