"""Drives shared in place (no upload, no copy).

Choosing what to share exposes a real disk, so it only works on the server PC itself, like the other
storage settings. Browsing and downloading work from anywhere, under the drive's access rule.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, DbSession, require_loopback, require_permission
from app.api.fileresponse import file_response, is_new_transfer
from app.core.database import SessionLocal
from app.core.net import client_ip
from app.models.enums import LogCategory, Permission, permission_names
from app.models.log import AuditLog
from app.models.storage import Folder
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.drives import (
    DiskOut,
    DriveContents,
    DriveFileOut,
    DriveFolderOut,
    ShareDriveRequest,
)
from app.schemas.files import FolderOut
from app.services import audit, drive_service, permissions
from app.services.drive_service import DriveError, DriveOfflineError

router = APIRouter(prefix="/drives", tags=["drives"])

RequireManageStorage = Depends(require_permission(Permission.MANAGE_STORAGE))
ServerPcOnly = Depends(require_loopback)


def _out(user: User, drive: Folder) -> FolderOut:
    perms = permission_names(permissions.folder_access(user, drive))
    return FolderOut.from_folder(drive, my_permissions=perms)


def _get_drive(db: DbSession, drive_id: int) -> Folder:
    drive = db.get(Folder, drive_id)
    if drive is None or drive.external_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared drive not found")
    return drive


def _offline() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="This drive isn't connected to the server PC right now.",
    )


# ── choosing what to share (server PC only) ───────────────────────────────────


@router.get("/available", response_model=list[DiskOut], dependencies=[ServerPcOnly])
def available(db: DbSession, _actor: User = RequireManageStorage) -> list[DiskOut]:
    shared = {Path(d.external_path) for d in drive_service.shared_drives(db) if d.external_path}
    return [
        DiskOut(
            path=d.path,
            label=d.label,
            total_bytes=d.total_bytes,
            free_bytes=d.free_bytes,
            is_shared=Path(d.path) in shared,
        )
        for d in drive_service.available_disks()
    ]


@router.post(
    "",
    response_model=FolderOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[ServerPcOnly],
)
def share_drive(
    payload: ShareDriveRequest,
    request: Request,
    db: DbSession,
    actor: User = RequireManageStorage,
) -> FolderOut:
    try:
        path = drive_service.validate(db, payload.path)
    except DriveError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    existing = drive_service.find_shared(db, path)
    if existing is not None:
        # Leave a running share exactly as it is, so nobody using it is interrupted.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This is already shared as “{existing.name}”",
        )
    name = payload.name.strip()
    taken = select(Folder.id).where(
        Folder.parent_id.is_(None), Folder.name == name, Folder.deleted_at.is_(None)
    )
    if not name or db.scalar(taken) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Something in Files already has that name. Choose another.",
        )

    drive = Folder(
        name=name,
        parent_id=None,
        owner_id=actor.id,
        materialized_path="/",
        external_path=str(path),
        is_restricted=payload.restricted,
    )
    db.add(drive)
    db.flush()
    audit.record(
        db,
        category=LogCategory.SERVER,
        action="drive_share",
        user_id=actor.id,
        target_type="folder",
        target_id=drive.id,
        request=request,
        message=f"Shared {path} as {name}",
    )
    db.commit()
    return _out(actor, drive)


@router.delete("/{drive_id}", response_model=MessageResponse, dependencies=[ServerPcOnly])
def stop_sharing(
    drive_id: int, request: Request, db: DbSession, actor: User = RequireManageStorage
) -> MessageResponse:
    """Forget the share. Nothing on the drive is touched."""
    drive = _get_drive(db, drive_id)
    name = drive.name
    audit.record(
        db,
        category=LogCategory.SERVER,
        action="drive_unshare",
        user_id=actor.id,
        target_type="folder",
        target_id=drive.id,
        request=request,
        message=f"Stopped sharing {drive.external_path} ({name})",
    )
    db.delete(drive)
    db.commit()
    return MessageResponse(message=f"Stopped sharing '{name}'")


# ── using a shared drive ──────────────────────────────────────────────────────


@router.get("/{drive_id}/items", response_model=DriveContents)
def list_items(
    drive_id: int,
    user: CurrentUser,
    db: DbSession,
    path: str = Query(default="", max_length=4096),
) -> DriveContents:
    drive = _get_drive(db, drive_id)
    permissions.assert_can(user, Permission.VIEW, drive)
    try:
        items, truncated = drive_service.list_items(db, drive, path)
    except DriveOfflineError:
        raise _offline() from None
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Windows doesn't let Mesh Share open this folder.",
        ) from None
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found on the drive"
        ) from None
    return DriveContents(
        drive=_out(user, drive),
        path=path.strip("/"),
        folders=[
            DriveFolderOut(name=i.name, path=i.path, modified_at=i.modified_at)
            for i in items
            if i.is_folder
        ],
        files=[
            DriveFileOut(
                name=i.name,
                path=i.path,
                modified_at=i.modified_at,
                size_bytes=i.size_bytes,
                mime_type=i.mime_type,
                extension=i.extension,
            )
            for i in items
            if not i.is_folder
        ],
        truncated=truncated,
    )


@router.get("/{drive_id}/download")
def download(
    drive_id: int,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    path: str = Query(min_length=1, max_length=4096),
    inline: bool = Query(default=False),
) -> FileResponse:
    """Stream a file straight from the drive, with seeking and resuming."""
    drive = _get_drive(db, drive_id)
    permissions.assert_can(user, Permission.DOWNLOAD, drive)
    try:
        target = drive_service.locate(db, drive, path)
        if not target.is_file():
            raise FileNotFoundError(path)
        with target.open("rb"):  # find out now, not halfway through a response
            pass
    except DriveOfflineError:
        raise _offline() from None
    except PermissionError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Another program on the server PC is using this file. Try again later.",
        ) from None
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found on the drive"
        ) from None

    task = None
    if is_new_transfer(request):
        action = "preview" if inline else "download"
        where = f"{drive.name}/{path.strip('/')}"
        task = BackgroundTask(_audit_access, user.id, drive.id, where, action, client_ip(request))
    mime = drive_service.mime_type_of(target.name)
    db.close()  # don't hold a pooled DB connection for the length of the transfer
    return file_response(target, name=target.name, mime_type=mime, inline=inline, background=task)


def _audit_access(user_id: int, drive_id: int, where: str, action: str, ip: str | None) -> None:
    with SessionLocal() as db:
        db.add(
            AuditLog(
                category=LogCategory.FILE,
                action=action,
                user_id=user_id,
                target_type="folder",
                target_id=str(drive_id),
                ip_address=ip,
                message=f"{'Previewed' if action == 'preview' else 'Downloaded'} {where}",
            )
        )
        db.commit()
