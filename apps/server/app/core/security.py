"""Security primitives: password hashing (Argon2) and JWT / refresh-token handling.

Access tokens are short-lived stateless JWTs. Refresh tokens are opaque random strings; only
their SHA-256 hash is stored (in the ``sessions`` table), so a database leak cannot be used
to mint sessions. This supports multi-session, expiry, revocation and "remember me".
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import (
    HashingError,
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)

from app.core.config import get_settings

# Argon2id with sensible interactive-login parameters. argon2-cffi picks strong defaults;
# these are explicit so they can be tuned per deployment without touching call sites.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)


_T = TypeVar("_T")

# Each check needs 64 MB. Limiting how many run at once keeps a whole office signing in together
# from exhausting the PC's memory, which would fail correct passwords.
_hash_slots = threading.BoundedSemaphore(4)
_HASH_ATTEMPTS = 5
_HASH_RETRY_SECONDS = 0.3


class ServerBusyError(Exception):
    """The PC is out of memory, so a password could be neither accepted nor rejected."""


def _with_memory_retry(work: Callable[[], _T]) -> _T:
    """Run an Argon2 operation, waiting out short spells where Windows has no memory to give."""
    for attempt in range(_HASH_ATTEMPTS):
        if attempt:
            time.sleep(_HASH_RETRY_SECONDS)
        try:
            with _hash_slots:
                return work()
        except VerifyMismatchError:
            raise  # a wrong password, not a failure to check it
        except (HashingError, VerificationError):
            continue
    raise ServerBusyError


def hash_password(plain_password: str) -> str:
    return _with_memory_retry(lambda: _hasher.hash(plain_password))


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _with_memory_retry(lambda: _hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the stored hash used weaker parameters and should be upgraded on next login."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
        return True


# ── JWT access tokens ─────────────────────────────────────────────────────────


def create_access_token(subject: str | int, extra_claims: dict[str, Any] | None = None) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_ttl_minutes)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT. Raises ``jwt.PyJWTError`` on any problem."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


# ── Opaque refresh tokens ───────────────────────────────────────────────────────


def generate_refresh_token() -> str:
    """A high-entropy opaque token handed to the client (stored only as a hash server-side)."""
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# ── Two-factor authentication (TOTP) ────────────────────────────────────────

_TOTP_ISSUER = "Mesh Share"


def generate_totp_secret() -> str:
    """A new base32 TOTP secret compatible with Google Authenticator / Authy."""
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, account_name: str) -> str:
    """The otpauth:// URI to encode as a QR code. Shows as "Mesh Share (<account>)" in the app."""
    return pyotp.TOTP(secret).provisioning_uri(name=account_name, issuer_name=_TOTP_ISSUER)


def verify_totp(secret: str, code: str) -> bool:
    """Verify a 6-digit code, allowing ±30s of clock drift."""
    if not secret or not code:
        return False
    return pyotp.TOTP(secret).verify(code.strip().replace(" ", ""), valid_window=1)


def generate_recovery_codes(count: int = 8) -> list[str]:
    """Human-friendly one-time recovery codes (shown once, stored only as hashes)."""
    return [
        f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}"
        for _ in range(count)
    ]


def hash_recovery_code(code: str) -> str:
    return hash_token(code.strip().lower().replace(" ", ""))
