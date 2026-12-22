"""Device authorization endpoints.

Admins (MANAGE_DEVICES) list/approve/block devices. Any caller can query the status of *their
own* device (by cookie) so the pending-approval screen can poll until approved.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import DbSession, require_permission
from app.core.config import get_settings, persist_runtime_overrides
from app.models.device import Device
from app.models.enums import DeviceStatus, LogCategory, Permission
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.devices import DeviceApprovalSettings, DeviceOut, DeviceStatusResponse
from app.services import audit, device_service

router = APIRouter(prefix="/devices", tags=["devices"])

RequireManageDevices = Depends(require_permission(Permission.MANAGE_DEVICES))


@router.get("/settings", response_model=DeviceApprovalSettings)
def get_device_settings(_actor: User = RequireManageDevices) -> DeviceApprovalSettings:
    return DeviceApprovalSettings(require_device_approval=get_settings().require_device_approval)


@router.put("/settings", response_model=DeviceApprovalSettings)
def update_device_settings(
    payload: DeviceApprovalSettings,
    request: Request,
    db: DbSession,
    actor: User = RequireManageDevices,
) -> DeviceApprovalSettings:
    """Switch between open-LAN mode (anyone on the network signs in with valid credentials)
    and gated mode (new devices wait for admin approval). Persisted across restarts."""
    settings = get_settings()
    settings.require_device_approval = payload.require_device_approval
    persist_runtime_overrides(settings)
    audit.record(
        db,
        category=LogCategory.SECURITY,
        action="device_approval_mode",
        user_id=actor.id,
        request=request,
        message=(
            "Device approval enabled — new devices now need admin approval"
            if payload.require_device_approval
            else "Device approval disabled — anyone on the LAN can sign in with valid credentials"
        ),
    )
    db.commit()
    return DeviceApprovalSettings(require_device_approval=settings.require_device_approval)


@router.get("/me", response_model=DeviceStatusResponse)
def my_device(request: Request, db: DbSession) -> DeviceStatusResponse:
    """Status of the caller's own device — safe to call while unauthenticated (pending screen)."""
    device_id = request.cookies.get(get_settings().device_cookie_name)
    if not device_id:
        return DeviceStatusResponse(status="unknown")
    device = db.scalar(select(Device).where(Device.device_id == device_id))
    return DeviceStatusResponse(status=device.status.value if device else "unknown")


@router.get("", response_model=list[DeviceOut])
def list_devices(
    request: Request,
    db: DbSession,
    _actor: User = RequireManageDevices,
    status_filter: str | None = None,
) -> list[DeviceOut]:
    query = select(Device).order_by(Device.created_at.desc())
    if status_filter:
        query = query.where(Device.status == DeviceStatus(status_filter))
    current_id = request.cookies.get(get_settings().device_cookie_name)
    return [
        DeviceOut.from_device(d, current=(d.device_id == current_id))
        for d in db.scalars(query).all()
    ]


def _get_device(db: DbSession, device_id: int) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return device


@router.post("/{device_id}/approve", response_model=DeviceOut)
def approve_device(
    device_id: int, request: Request, db: DbSession, actor: User = RequireManageDevices
) -> DeviceOut:
    device = _get_device(db, device_id)
    device_service.approve(db, device, actor)
    audit.record(
        db,
        category=LogCategory.SECURITY,
        action="device_approve",
        user_id=actor.id,
        target_type="device",
        target_id=device.id,
        request=request,
        message=f"Approved device '{device.name}' ({device.last_ip})",
    )
    db.commit()
    return DeviceOut.from_device(device)


@router.post("/{device_id}/block", response_model=DeviceOut)
def block_device(
    device_id: int, request: Request, db: DbSession, actor: User = RequireManageDevices
) -> DeviceOut:
    device = _get_device(db, device_id)
    device_service.block(db, device)
    audit.record(
        db,
        category=LogCategory.SECURITY,
        action="device_block",
        user_id=actor.id,
        target_type="device",
        target_id=device.id,
        request=request,
        message=f"Blocked device '{device.name}' ({device.last_ip})",
    )
    db.commit()
    return DeviceOut.from_device(device)


@router.delete("/{device_id}", response_model=MessageResponse)
def delete_device(
    device_id: int, request: Request, db: DbSession, actor: User = RequireManageDevices
) -> MessageResponse:
    device = _get_device(db, device_id)
    name = device.name
    db.delete(device)
    audit.record(
        db,
        category=LogCategory.SECURITY,
        action="device_delete",
        user_id=actor.id,
        target_type="device",
        target_id=device_id,
        request=request,
        message=f"Removed device '{name}'",
    )
    db.commit()
    return MessageResponse(message=f"Removed device '{name}'")
