"""Device authorization: decide whether a machine may sign accounts in, gated by admin approval.

Trust rules, in order:
  1. Loopback (the server host / admin PC) is always trusted — the Owner must be able to set up.
  2. If ``require_device_approval`` is disabled, every device is trusted (simple deployments).
  3. Otherwise a device must be explicitly ``approved`` by an administrator; unknown devices are
     recorded as ``pending`` and denied a session until approved.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.config import get_settings
from app.core.time import utcnow
from app.models.device import Device
from app.models.enums import DeviceStatus
from app.models.user import User

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@dataclass(frozen=True)
class DeviceDecision:
    device: Device
    allowed: bool
    reason: str  # "approved", "trusted_host", "pending", "blocked"


def new_device_id() -> str:
    return secrets.token_urlsafe(32)


def is_loopback(ip: str | None) -> bool:
    return ip in _LOOPBACK if ip else False


def _derive_name(user_agent: str | None) -> str:
    if not user_agent:
        return "Unknown device"
    ua = user_agent
    browser = next((b for b in ("Edg", "Chrome", "Firefox", "Safari") if b in ua), "Browser")
    browser = "Edge" if browser == "Edg" else browser
    os_name = next((o for o in ("Windows", "Mac", "Linux") if o in ua), "PC")
    return f"{browser} on {os_name}"


def resolve_for_login(
    db: OrmSession, *, device_id: str, ip: str | None, user_agent: str | None, user: User
) -> DeviceDecision:
    """Find-or-create the device and decide whether ``user`` may sign in from it now."""
    settings = get_settings()
    trusted_context = is_loopback(ip) or not settings.require_device_approval

    device = db.scalar(select(Device).where(Device.device_id == device_id))
    now = utcnow()

    if device is None:
        device = Device(
            device_id=device_id,
            name=_derive_name(user_agent),
            status=DeviceStatus.APPROVED if trusted_context else DeviceStatus.PENDING,
            first_user_id=user.id,
            first_username=user.username,
            user_agent=user_agent,
            first_ip=ip,
            last_ip=ip,
            last_seen_at=now,
        )
        if trusted_context:
            device.approved_at = now
        db.add(device)
        db.flush()
    else:
        device.last_ip = ip
        device.last_seen_at = now
        # A previously-seen device on a trusted context gets promoted (e.g. host reconnecting).
        if trusted_context and device.status == DeviceStatus.PENDING:
            device.status = DeviceStatus.APPROVED
            device.approved_at = now
        db.flush()

    if device.status == DeviceStatus.BLOCKED:
        return DeviceDecision(device, False, "blocked")
    if device.status == DeviceStatus.APPROVED:
        return DeviceDecision(device, True, "trusted_host" if trusted_context else "approved")
    return DeviceDecision(device, False, "pending")


def approve(db: OrmSession, device: Device, admin: User) -> None:
    device.status = DeviceStatus.APPROVED
    device.approved_by = admin.id
    device.approved_at = utcnow()
    db.flush()


def block(db: OrmSession, device: Device) -> None:
    device.status = DeviceStatus.BLOCKED
    db.flush()
