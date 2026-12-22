"""Share-link logic: creation, condition checks, and race-safe download accounting.

Security notes:
* Passwords are Argon2-hashed; the public metadata never reveals whether a file exists beyond
  the token, nor the password.
* The download limit is enforced with a single atomic ``UPDATE ... WHERE download_count < max``
  so concurrent downloads can never push the count past the limit.
* Downloading is a two-step flow: authorize (checks password/expiry/limit) returns a short-lived
  signed token; the actual file stream requires that token and re-checks every condition.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any, cast

import jwt
from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session as OrmSession

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.core.time import as_aware_utc, utcnow
from app.models.share import ShareLink
from app.models.storage import File

_DL_PURPOSE = "share-download"
_DL_TOKEN_TTL_SECONDS = 300


def create_share(
    db: OrmSession,
    file: File,
    *,
    created_by: int,
    password: str | None,
    expires_in_hours: int | None,
    max_downloads: int | None,
    allow_download: bool,
    note: str,
) -> ShareLink:
    share = ShareLink(
        token=secrets.token_urlsafe(16),
        file_id=file.id,
        created_by=created_by,
        password_hash=hash_password(password) if password else None,
        expires_at=utcnow() + timedelta(hours=expires_in_hours) if expires_in_hours else None,
        max_downloads=max_downloads,
        allow_download=allow_download,
        note=note,
    )
    db.add(share)
    db.flush()
    return share


def get_share(db: OrmSession, token: str) -> ShareLink | None:
    return db.scalar(select(ShareLink).where(ShareLink.token == token))


def is_expired(share: ShareLink) -> bool:
    return share.expires_at is not None and as_aware_utc(share.expires_at) <= utcnow()


def is_revoked(share: ShareLink) -> bool:
    return share.revoked_at is not None


def downloads_left(share: ShareLink) -> int | None:
    if share.max_downloads is None:
        return None
    return max(0, share.max_downloads - share.download_count)


def is_usable(share: ShareLink) -> bool:
    """Active, not expired, and not out of downloads."""
    if is_revoked(share) or is_expired(share):
        return False
    left = downloads_left(share)
    return left is None or left > 0


def check_password(share: ShareLink, password: str) -> bool:
    if share.password_hash is None:
        return True
    return verify_password(password or "", share.password_hash)


def revoke(db: OrmSession, share: ShareLink) -> None:
    if share.revoked_at is None:
        share.revoked_at = utcnow()
        db.flush()


def consume_download_slot(db: OrmSession, share: ShareLink) -> bool:
    """Atomically increment the download count if a slot is available. Returns success.

    A single guarded UPDATE guarantees the ``max_downloads`` limit is never exceeded, even under
    concurrent downloads.
    """
    stmt = (
        update(ShareLink)
        .where(
            ShareLink.id == share.id,
            ShareLink.revoked_at.is_(None),
            (ShareLink.max_downloads.is_(None))
            | (ShareLink.download_count < ShareLink.max_downloads),
        )
        .values(download_count=ShareLink.download_count + 1)
    )
    result = cast("CursorResult[Any]", db.execute(stmt))
    db.commit()
    return (result.rowcount or 0) > 0


# ── short-lived download tokens ─────────────────────────────────────────────


def make_download_token(share: ShareLink) -> str:
    settings = get_settings()
    now = utcnow()
    payload: dict[str, Any] = {
        "purpose": _DL_PURPOSE,
        "share": share.token,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=_DL_TOKEN_TTL_SECONDS)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_download_token(token: str, share_token: str) -> bool:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return False
    return payload.get("purpose") == _DL_PURPOSE and payload.get("share") == share_token


DOWNLOAD_TOKEN_TTL = _DL_TOKEN_TTL_SECONDS
