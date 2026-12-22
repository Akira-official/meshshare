"""Schemas for device authorization."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.models.device import Device


class DeviceOut(BaseModel):
    id: int
    name: str
    status: str
    first_username: str | None
    user_agent: str | None
    first_ip: str | None
    last_ip: str | None
    last_seen_at: datetime | None
    approved_at: datetime | None
    created_at: datetime
    current: bool = False

    @classmethod
    def from_device(cls, device: Device, *, current: bool = False) -> DeviceOut:
        return cls(
            id=device.id,
            name=device.name,
            status=device.status.value,
            first_username=device.first_username,
            user_agent=device.user_agent,
            first_ip=device.first_ip,
            last_ip=device.last_ip,
            last_seen_at=device.last_seen_at,
            approved_at=device.approved_at,
            created_at=device.created_at,
            current=current,
        )


class DeviceStatusResponse(BaseModel):
    """Minimal status for the caller's own device (used by the pending-approval screen)."""

    status: str  # "approved" | "pending" | "blocked" | "unknown"


class DeviceApprovalSettings(BaseModel):
    """The network gate mode: open LAN (False) or admin-approval required (True)."""

    require_device_approval: bool
