"""Helpers for setting and clearing the auth cookies consistently across endpoints."""

from __future__ import annotations

from fastapi import Response

from app.core.config import get_settings

# The refresh cookie is scoped to the auth endpoints so it is not sent on every request.
REFRESH_COOKIE_PATH = "/api/auth"


def set_auth_cookies(
    response: Response, *, access_token: str, refresh_token: str, remember_me: bool
) -> None:
    settings = get_settings()
    access_max_age = settings.access_token_ttl_minutes * 60
    refresh_days = settings.remember_me_ttl_days if remember_me else settings.refresh_token_ttl_days
    refresh_max_age = refresh_days * 24 * 60 * 60

    response.set_cookie(
        key=settings.access_cookie_name,
        value=access_token,
        max_age=access_max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=refresh_max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=REFRESH_COOKIE_PATH,
    )


def clear_auth_cookies(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(settings.access_cookie_name, path="/")
    response.delete_cookie(settings.refresh_cookie_name, path=REFRESH_COOKIE_PATH)


def set_device_cookie(response: Response, device_id: str) -> None:
    """Persist the device identity. Kept across logout — it identifies the machine, not the user."""
    settings = get_settings()
    response.set_cookie(
        key=settings.device_cookie_name,
        value=device_id,
        max_age=settings.device_cookie_ttl_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
