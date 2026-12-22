"""Storage-location endpoints.

Like the mirror drive, these are restricted to the server (admin) PC (loopback) and require
MANAGE_STORAGE — moving the file store is a physical, machine-local operation.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import DbSession, require_loopback, require_permission
from app.core.config import get_settings, persist_runtime_overrides
from app.models.enums import LogCategory, Permission
from app.models.user import User
from app.schemas.storage import (
    StorageConfigOut,
    StorageRelocateRequest,
    StorageRelocateResult,
    UploadLimit,
)
from app.services import audit, storage_service
from app.services.storage_service import StorageError

router = APIRouter(
    prefix="/storage",
    tags=["storage"],
    dependencies=[Depends(require_loopback)],
)

RequireManageStorage = Depends(require_permission(Permission.MANAGE_STORAGE))


@router.get("", response_model=StorageConfigOut)
def get_storage(db: DbSession, _actor: User = RequireManageStorage) -> StorageConfigOut:
    return StorageConfigOut.from_config(storage_service.get_or_create_config(db))


@router.put("", response_model=StorageRelocateResult)
def relocate_storage(
    payload: StorageRelocateRequest,
    request: Request,
    db: DbSession,
    actor: User = RequireManageStorage,
) -> StorageRelocateResult:
    """Move the file store to a chosen disk/folder (empty = default); migrates existing files."""
    try:
        config, moved = storage_service.relocate(db, payload.target_path)
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="storage_relocate",
        user_id=actor.id,
        target_type="storage",
        request=request,
        message=(
            f"Storage moved to {config.custom_path} ({moved} files)"
            if config.custom_path
            else f"Storage reset to default ({moved} files)"
        ),
    )
    db.commit()
    out = StorageConfigOut.from_config(config)
    return StorageRelocateResult(
        custom_path=out.custom_path,
        effective_path=out.effective_path,
        is_custom=out.is_custom,
        last_moved_at=out.last_moved_at,
        files_moved=moved,
    )


@router.get("/upload-limit", response_model=UploadLimit)
def get_upload_limit(_actor: User = RequireManageStorage) -> UploadLimit:
    return UploadLimit(max_upload_bytes=get_settings().max_upload_bytes)


@router.put("/upload-limit", response_model=UploadLimit)
def set_upload_limit(
    payload: UploadLimit, request: Request, db: DbSession, actor: User = RequireManageStorage
) -> UploadLimit:
    """Change the largest allowed file. Applies at once and survives restarts."""
    settings = get_settings()
    settings.max_upload_bytes = payload.max_upload_bytes
    persist_runtime_overrides(settings)
    audit.record(
        db,
        category=LogCategory.SERVER,
        action="upload_limit",
        user_id=actor.id,
        request=request,
        message=f"Largest upload set to {payload.max_upload_bytes / 1024**3:g} GB",
    )
    db.commit()
    return payload
