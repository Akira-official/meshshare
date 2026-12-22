"""Shared FastAPI dependencies: DB session, current user, and permission guards."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session as OrmSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.enums import Permission
from app.models.user import User

DbSession = Annotated[OrmSession, Depends(get_db)]

_UNAUTHENTICATED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def _extract_access_token(request: Request) -> str | None:
    # Prefer the httpOnly cookie (browsers); fall back to a Bearer header (API clients).
    cookie = request.cookies.get(get_settings().access_cookie_name)
    if cookie:
        return cookie
    auth = request.headers.get("authorization")
    if auth and auth.lower().startswith("bearer "):
        return auth[7:]
    return None


def get_current_user(request: Request, db: DbSession) -> User:
    token = _extract_access_token(request)
    if not token:
        raise _UNAUTHENTICATED
    try:
        payload = decode_access_token(token)
        if payload.get("type") != "access":
            raise _UNAUTHENTICATED
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _UNAUTHENTICATED from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _UNAUTHENTICATED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def require_loopback(request: Request) -> None:
    """Restrict an endpoint to the server (admin) PC itself.

    Uses the real socket peer (``request.client.host``), never a spoofable ``X-Forwarded-For``
    header, so LAN browsers (192.168.x.x) are always rejected. The desktop app loads the UI from
    127.0.0.1, so it passes; everyone else does not.
    """
    host = request.client.host if request.client else None
    if host not in _LOOPBACK_HOSTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This setting can only be changed on the server PC.",
        )


def require_permission(*required: Permission) -> Callable[..., User]:
    """Dependency factory enforcing that the current user holds every given permission.

    Usage: ``dependencies=[Depends(require_permission(Permission.MANAGE_USERS))]`` or as a
    parameter to receive the user: ``user: User = Depends(require_permission(...))``.
    """

    def _guard(user: CurrentUser) -> User:
        for permission in required:
            if not user.has_permission(permission):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Missing required permission: {permission.name}",
                )
        return user

    return _guard
