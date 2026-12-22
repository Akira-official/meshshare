"""Trash endpoints: see deleted items, restore them, or remove them permanently."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse

from app.api.deps import CurrentUser, DbSession
from app.models.enums import LogCategory, Permission
from app.models.storage import File, Folder
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.services import audit, files_service, permissions, trash_service

router = APIRouter(prefix="/trash", tags=["trash"])

Kind = Literal["file", "folder"]


class TrashItem(BaseModel):
    kind: Kind
    id: int
    name: str
    location: str
    size_bytes: int
    deleted_at: datetime


class TrashOut(BaseModel):
    items: list[TrashItem]
    total_bytes: int
    can_purge: bool


def _can_manage(user: User, item: File | Folder) -> bool:
    """Whoever may delete something here may also see it in trash and bring it back."""
    if isinstance(item, File):
        return permissions.can(user, Permission.DELETE, item.folder)
    return permissions.can(user, Permission.DELETE_FOLDER, item)


def _can_purge(user: User) -> bool:
    # Destroying data is irreversible, so it takes more than ordinary delete rights.
    return user.has_permission(Permission.MANAGE_STORAGE)


def _location(db: DbSession, item: File | Folder) -> str:
    if isinstance(item, File):
        crumbs = files_service.build_breadcrumbs(db, item.folder)
    else:
        crumbs = files_service.build_breadcrumbs(db, item)[:-1]
    return " / ".join(["Home", *(c.name for c in crumbs)])


def _visible(db: DbSession, user: User) -> list[File | Folder]:
    folders, files = trash_service.list_trash(db)
    items: list[File | Folder] = [*folders, *files]
    return [i for i in items if _can_manage(user, i)]


def _get(db: DbSession, user: User, kind: Kind, item_id: int) -> File | Folder:
    item: File | Folder | None = (
        db.get(File, item_id) if kind == "file" else db.get(Folder, item_id)
    )
    if item is None or item.deleted_at is None or not _can_manage(user, item):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found in trash")
    return item


def _require_purge(user: User) -> None:
    if not _can_purge(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only storage managers can delete files permanently",
        )


@router.get("", response_model=TrashOut)
def list_trash(user: CurrentUser, db: DbSession) -> TrashOut:
    items = []
    for item in _visible(db, user):
        files = [item] if isinstance(item, File) else trash_service.folder_files(db, item)
        assert item.deleted_at is not None
        items.append(
            TrashItem(
                kind="file" if isinstance(item, File) else "folder",
                id=item.id,
                name=item.original_name or item.name,
                location=_location(db, item),
                size_bytes=sum(f.size_bytes + sum(v.size_bytes for v in f.versions) for f in files),
                deleted_at=item.deleted_at,
            )
        )
    items.sort(key=lambda i: i.deleted_at, reverse=True)
    return TrashOut(
        items=items, total_bytes=sum(i.size_bytes for i in items), can_purge=_can_purge(user)
    )


@router.post("/{kind}/{item_id}/restore", response_model=MessageResponse)
def restore_item(
    kind: Kind, item_id: int, request: Request, user: CurrentUser, db: DbSession
) -> MessageResponse:
    item = _get(db, user, kind, item_id)
    parent = item.folder if isinstance(item, File) else item.parent
    if parent is not None and files_service.folder_in_trash(db, parent):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Its folder is in trash too. Restore the folder first.",
        )
    trash_service.restore(db, item)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="trash_restore",
        user_id=user.id,
        target_type=kind,
        target_id=item.id,
        request=request,
        message=f"Restored {item.name} from trash",
    )
    db.commit()
    return MessageResponse(message=f"Restored '{item.name}'")


@router.delete("/{kind}/{item_id}", response_model=MessageResponse)
def purge_item(
    kind: Kind, item_id: int, request: Request, user: CurrentUser, db: DbSession
) -> JSONResponse:
    item = _get(db, user, kind, item_id)
    _require_purge(user)
    name = item.original_name or item.name
    result = trash_service.purge(db, item)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="trash_purge",
        user_id=user.id,
        target_type=kind,
        target_id=item_id,
        request=request,
        message=f"Permanently deleted {name} ({result.files} files)",
    )
    db.commit()
    return JSONResponse(
        {"message": f"Permanently deleted '{name}'"},
        background=BackgroundTask(trash_service.delete_blobs, result.storage_keys),
    )


@router.delete("", response_model=MessageResponse)
def empty_trash(request: Request, user: CurrentUser, db: DbSession) -> JSONResponse:
    _require_purge(user)
    keys: list[str] = []
    count = 0
    for item in _visible(db, user):
        result = trash_service.purge(db, item)
        keys += result.storage_keys
        count += 1
    audit.record(
        db,
        category=LogCategory.FILE,
        action="trash_empty",
        user_id=user.id,
        request=request,
        message=f"Emptied trash ({count} items)",
    )
    db.commit()
    return JSONResponse(
        {"message": f"Permanently deleted {count} item{'' if count == 1 else 's'}"},
        background=BackgroundTask(trash_service.delete_blobs, keys),
    )
