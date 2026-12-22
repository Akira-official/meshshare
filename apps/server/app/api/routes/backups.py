"""Backup & restore endpoints (all require MANAGE_BACKUP).

Everything a full recovery needs — database, files, versions, config — is packaged into one
downloadable archive. Restore is destructive but always takes an automatic safety backup first.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import DbSession, require_permission
from app.core.paths import get_data_paths
from app.models.enums import LogCategory, LogStatus, Permission
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.backup import (
    BackupOut,
    BackupScheduleOut,
    BackupScheduleUpdate,
    CreateBackupRequest,
)
from app.services import audit, backup_scheduler, backup_service
from app.services.backup_service import BackupError

router = APIRouter(prefix="/backups", tags=["backups"])

RequireBackup = Depends(require_permission(Permission.MANAGE_BACKUP))

_LABEL_RE = re.compile(r"[^a-zA-Z0-9._-]+")


# ── automatic schedule (defined before /{name} routes to avoid path capture) ──


@router.get("/schedule", response_model=BackupScheduleOut)
def get_schedule(db: DbSession, _actor: User = RequireBackup) -> BackupScheduleOut:
    return BackupScheduleOut.from_schedule(backup_scheduler.get_or_create_schedule(db))


@router.put("/schedule", response_model=BackupScheduleOut)
def update_schedule(
    payload: BackupScheduleUpdate, request: Request, db: DbSession, actor: User = RequireBackup
) -> BackupScheduleOut:
    fields = payload.model_dump(exclude_unset=True)
    if "frequency" in fields and fields["frequency"] is not None:
        fields["frequency"] = payload.frequency  # keep the enum, not its value
    schedule = backup_scheduler.update_schedule(db, **fields)
    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_schedule_update",
        user_id=actor.id,
        target_type="backup_schedule",
        request=request,
        message=(
            f"Backup schedule {'enabled' if schedule.enabled else 'disabled'} "
            f"({schedule.frequency.value})"
        ),
    )
    db.commit()
    return BackupScheduleOut.from_schedule(schedule)


@router.get("", response_model=list[BackupOut])
def list_backups(_actor: User = RequireBackup) -> list[BackupOut]:
    return [BackupOut.from_info(info) for info in backup_service.list_backups()]


@router.post("", response_model=BackupOut, status_code=status.HTTP_201_CREATED)
def create_backup(
    payload: CreateBackupRequest, request: Request, db: DbSession, actor: User = RequireBackup
) -> BackupOut:
    label = _LABEL_RE.sub("", payload.label)[:40]
    try:
        info = backup_service.create_backup(actor.username, label=label)
    except BackupError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_create",
        user_id=actor.id,
        target_type="backup",
        target_id=info.name,
        request=request,
        message=f"Created backup {info.name} ({info.file_count} files)",
    )
    db.commit()
    return BackupOut.from_info(info)


@router.get("/{name}/download")
def download_backup(
    name: str, request: Request, db: DbSession, actor: User = RequireBackup
) -> FileResponse:
    try:
        path = backup_service.backup_path(name)
    except BackupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_download",
        user_id=actor.id,
        target_type="backup",
        target_id=name,
        request=request,
        message=f"Downloaded backup {name}",
    )
    db.commit()
    return FileResponse(path, filename=name, media_type="application/zip")


@router.post("/upload", response_model=BackupOut, status_code=status.HTTP_201_CREATED)
def upload_backup(
    request: Request,
    db: DbSession,
    file: Annotated[UploadFile, File(...)],
    actor: User = RequireBackup,
) -> BackupOut:
    tmp = get_data_paths().tmp_dir / f"upload-backup-{uuid.uuid4().hex}.zip"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tmp.open("wb") as out:
            while chunk := file.file.read(1024 * 1024):
                out.write(chunk)
        info = backup_service.import_backup(tmp, file.filename or "backup.zip")
    except BackupError as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_upload",
        user_id=actor.id,
        target_type="backup",
        target_id=info.name,
        request=request,
        message=f"Uploaded backup {info.name}",
    )
    db.commit()
    return BackupOut.from_info(info)


@router.post("/{name}/restore", response_model=MessageResponse)
def restore_backup(
    name: str, request: Request, db: DbSession, actor: User = RequireBackup
) -> MessageResponse:
    # Record the intent BEFORE restoring — the restore replaces the database.
    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_restore",
        status=LogStatus.SUCCESS,
        user_id=actor.id,
        target_type="backup",
        target_id=name,
        request=request,
        message=f"Restoring system from backup {name}",
    )
    db.commit()

    try:
        backup_service.restore_backup(name, restored_by=actor.username)
    except BackupError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return MessageResponse(message=f"System restored from {name}. You may need to sign in again.")


@router.delete("/{name}", response_model=MessageResponse)
def delete_backup(
    name: str, request: Request, db: DbSession, actor: User = RequireBackup
) -> MessageResponse:
    try:
        backup_service.delete_backup(name)
    except BackupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="backup_delete",
        user_id=actor.id,
        target_type="backup",
        target_id=name,
        request=request,
        message=f"Deleted backup {name}",
    )
    db.commit()
    return MessageResponse(message=f"Deleted backup {name}")
