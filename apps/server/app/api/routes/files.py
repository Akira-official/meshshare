"""File & folder endpoints. Every operation is gated by the folder-tree permission engine."""

from __future__ import annotations

import shutil
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, UploadFile, status
from fastapi import File as UploadField
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect

from app.api.deps import CurrentUser, DbSession
from app.api.fileresponse import file_response, is_new_transfer
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.net import client_ip
from app.models.enums import LogCategory, Permission, permission_names
from app.models.log import AuditLog
from app.models.storage import File as FileModel
from app.models.storage import FileVersion, Folder
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.files import (
    CreateFolderRequest,
    FileDetail,
    FileOut,
    FilesOverview,
    FileVersionOut,
    FolderContents,
    FolderOut,
    SearchResults,
    UpdateFileRequest,
    UpdateFolderRequest,
)
from app.services import (
    audit,
    files_service,
    mirror_service,
    permissions,
    storage,
    trash_service,
)
from app.services.files_service import materialized_path_for, sanitize_filename
from app.services.notifications import hub

router = APIRouter(prefix="/files", tags=["files"])


# ── helpers ─────────────────────────────────────────────────────────────────


def get_folder(db: DbSession, folder_id: int) -> Folder:
    folder = db.get(Folder, folder_id)
    if folder is None or files_service.folder_in_trash(db, folder):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Folder not found")
    return folder


def _get_file(db: DbSession, file_id: int) -> FileModel:
    file = db.get(FileModel, file_id)
    if file is None or not files_service.is_available(db, file):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return file


def _perms(user: CurrentUser, folder: Folder) -> list[str]:
    return permission_names(permissions.folder_access(user, folder))


def _sibling_folder_exists(db: DbSession, parent_id: int | None, name: str) -> bool:
    return (
        db.scalar(
            select(Folder).where(
                Folder.parent_id.is_(parent_id)
                if parent_id is None
                else Folder.parent_id == parent_id,
                Folder.name == name,
                Folder.deleted_at.is_(None),
            )
        )
        is not None
    )


# ── listing ───────────────────────────────────────────────────────────────────


@router.get("/folders", response_model=FolderContents)
def list_root(user: CurrentUser, db: DbSession) -> FolderContents:
    top = db.scalars(
        select(Folder).where(Folder.parent_id.is_(None), Folder.deleted_at.is_(None))
    ).all()
    visible = [f for f in top if permissions.is_visible(user, f)]
    return FolderContents(
        folder=None,
        breadcrumbs=[],
        folders=[FolderOut.from_folder(f, my_permissions=_perms(user, f)) for f in visible],
        files=[],
        my_permissions=permission_names(user.effective_permissions),
    )


@router.get("/search", response_model=SearchResults)
def search(
    user: CurrentUser,
    db: DbSession,
    q: str = Query(min_length=1, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
) -> SearchResults:
    """Local name search across folders and files, filtered to what the user may VIEW."""
    # Escape LIKE wildcards so searching for "50%" or "final_cut" means exactly that.
    literal = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    term = f"%{literal}%"
    # Over-fetch, then RBAC-filter; cap the scan so a huge tree can't stall the request.
    scan_cap = 500

    folder_rows = db.scalars(
        select(Folder)
        .where(Folder.deleted_at.is_(None), Folder.name.ilike(term, escape="\\"))
        .limit(scan_cap)
    ).all()
    # Items inside a trashed folder aren't marked themselves, so filter them by ancestry.
    trashed = set(db.scalars(select(Folder.id).where(Folder.deleted_at.is_not(None))).all())

    def live(folder: Folder) -> bool:
        return trashed.isdisjoint(files_service.ancestor_ids(folder))

    visible_folders = [f for f in folder_rows if live(f) and permissions.is_visible(user, f)][
        :limit
    ]

    file_rows = db.scalars(
        select(FileModel)
        .join(Folder, Folder.id == FileModel.folder_id)
        .where(
            FileModel.deleted_at.is_(None),
            Folder.deleted_at.is_(None),
            or_(
                FileModel.name.ilike(term, escape="\\"),
                FileModel.extension == q.strip().lstrip(".").lower(),
            ),
        )
        .limit(scan_cap)
    ).all()
    visible_files = [
        f for f in file_rows if live(f.folder) and permissions.can(user, Permission.VIEW, f.folder)
    ][:limit]

    truncated = len(folder_rows) >= scan_cap or len(file_rows) >= scan_cap
    return SearchResults(
        query=q,
        folders=[FolderOut.from_folder(f, my_permissions=_perms(user, f)) for f in visible_folders],
        files=[FileOut.from_file(f) for f in visible_files],
        truncated=truncated,
    )


@router.get("/overview", response_model=FilesOverview)
def overview(user: CurrentUser, db: DbSession) -> FilesOverview:
    """Dashboard summary: recently changed files the user may see, and disk space."""
    trashed = set(db.scalars(select(Folder.id).where(Folder.deleted_at.is_not(None))).all())
    recent: list[FileOut] = []
    rows = db.scalars(
        select(FileModel)
        .where(FileModel.deleted_at.is_(None))
        .order_by(FileModel.updated_at.desc())
        .limit(200)
    ).all()
    for f in rows:
        if f.folder_id in trashed or not trashed.isdisjoint(files_service.ancestor_ids(f.folder)):
            continue
        if permissions.can(user, Permission.VIEW, f.folder):
            recent.append(FileOut.from_file(f))
        if len(recent) == 8:
            break
    count, total = db.execute(
        select(func.count(FileModel.id), func.coalesce(func.sum(FileModel.size_bytes), 0)).where(
            FileModel.deleted_at.is_(None)
        )
    ).one()
    disk = shutil.disk_usage(storage.staging_dir())
    return FilesOverview(
        recent=recent,
        file_count=count,
        files_bytes=total,
        disk_total=disk.total,
        disk_free=disk.free,
    )


@router.get("/folders/{folder_id}", response_model=FolderContents)
def list_folder(folder_id: int, user: CurrentUser, db: DbSession) -> FolderContents:
    folder = get_folder(db, folder_id)
    permissions.assert_can(user, Permission.VIEW, folder)

    subfolders = db.scalars(
        select(Folder).where(Folder.parent_id == folder.id, Folder.deleted_at.is_(None))
    ).all()
    files = db.scalars(
        select(FileModel).where(FileModel.folder_id == folder.id, FileModel.deleted_at.is_(None))
    ).all()

    my_perms = _perms(user, folder)
    return FolderContents(
        folder=FolderOut.from_folder(folder, my_permissions=my_perms),
        breadcrumbs=files_service.build_breadcrumbs(db, folder),
        folders=[
            FolderOut.from_folder(f, my_permissions=_perms(user, f))
            for f in subfolders
            if permissions.is_visible(user, f)
        ],
        files=[FileOut.from_file(f) for f in files],
        my_permissions=my_perms,
    )


# ── folder CRUD ───────────────────────────────────────────────────────────────


@router.post("/folders", response_model=FolderOut, status_code=status.HTTP_201_CREATED)
def create_folder(
    payload: CreateFolderRequest, request: Request, user: CurrentUser, db: DbSession
) -> FolderOut:
    name = payload.name.strip()
    if payload.parent_id is not None:
        parent = get_folder(db, payload.parent_id)
        permissions.assert_can(user, Permission.CREATE_FOLDER, parent)
    else:
        parent = None
        if not user.has_permission(Permission.CREATE_FOLDER):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Missing CREATE_FOLDER"
            )

    if _sibling_folder_exists(db, payload.parent_id, name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A folder with that name already exists here",
        )

    folder = Folder(
        name=name,
        parent_id=payload.parent_id,
        owner_id=user.id,
        materialized_path=materialized_path_for(parent),
    )
    db.add(folder)
    db.flush()
    audit.record(
        db,
        category=LogCategory.FILE,
        action="folder_create",
        user_id=user.id,
        target_type="folder",
        target_id=folder.id,
        request=request,
        message=f"Created folder {name}",
    )
    db.commit()
    return FolderOut.from_folder(folder, my_permissions=_perms(user, folder))


@router.patch("/folders/{folder_id}", response_model=FolderOut)
def update_folder(
    folder_id: int, payload: UpdateFolderRequest, request: Request, user: CurrentUser, db: DbSession
) -> FolderOut:
    folder = get_folder(db, folder_id)

    if payload.name is not None and payload.name.strip() != folder.name:
        permissions.assert_can(user, Permission.RENAME, folder)
        new_name = payload.name.strip()
        if _sibling_folder_exists(db, folder.parent_id, new_name):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Name already in use")
        folder.name = new_name

    if payload.is_hidden is not None or payload.is_read_only is not None:
        if not user.has_permission(Permission.MANAGE_PERMISSIONS):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Missing MANAGE_PERMISSIONS"
            )
        permissions.assert_can(user, Permission.VIEW, folder)
        if payload.is_hidden is not None:
            folder.is_hidden = payload.is_hidden
        if payload.is_read_only is not None:
            folder.is_read_only = payload.is_read_only

    if payload.parent_id != folder.parent_id and (
        payload.parent_id is not None or "parent_id" in payload.model_fields_set
    ):
        _move_folder(db, user, folder, payload.parent_id)

    db.flush()
    audit.record(
        db,
        category=LogCategory.FILE,
        action="folder_update",
        user_id=user.id,
        target_type="folder",
        target_id=folder.id,
        request=request,
        message=f"Updated folder {folder.name}",
    )
    db.commit()
    return FolderOut.from_folder(folder, my_permissions=_perms(user, folder))


def _move_folder(
    db: DbSession, user: CurrentUser, folder: Folder, new_parent_id: int | None
) -> None:
    permissions.assert_can(user, Permission.MOVE, folder)
    new_parent = None
    if new_parent_id is not None:
        new_parent = get_folder(db, new_parent_id)
        permissions.assert_can(user, Permission.CREATE_FOLDER, new_parent)
        # Prevent moving a folder into itself or one of its descendants.
        subtree_prefix = f"{folder.materialized_path}{folder.id}/"
        if new_parent.id == folder.id or (
            new_parent.materialized_path + f"{new_parent.id}/"
        ).startswith(subtree_prefix):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot move a folder into itself"
            )
    if _sibling_folder_exists(db, new_parent_id, folder.name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Name already in use in target"
        )

    old_prefix = f"{folder.materialized_path}{folder.id}/"
    new_self_path = materialized_path_for(new_parent)
    new_prefix = f"{new_self_path}{folder.id}/"

    # Rewrite the materialized path of every descendant, then the folder itself.
    descendants = db.scalars(
        select(Folder).where(Folder.materialized_path.like(f"{old_prefix}%"))
    ).all()
    for d in descendants:
        d.materialized_path = new_prefix + d.materialized_path[len(old_prefix) :]
    folder.parent_id = new_parent_id
    folder.materialized_path = new_self_path


@router.delete("/folders/{folder_id}", response_model=MessageResponse)
def delete_folder(
    folder_id: int, request: Request, user: CurrentUser, db: DbSession
) -> MessageResponse:
    folder = get_folder(db, folder_id)
    permissions.assert_can(user, Permission.DELETE_FOLDER, folder)

    name = folder.name
    trash_service.move_to_trash(folder)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="folder_delete",
        user_id=user.id,
        target_type="folder",
        target_id=folder.id,
        request=request,
        message=f"Deleted folder {name}",
    )
    db.commit()
    return MessageResponse(message=f"Moved folder '{name}' to trash")


# ── uploads & downloads ─────────────────────────────────────────────────────


@router.post(
    "/folders/{folder_id}/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED
)
def upload_file(
    folder_id: int,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, UploadField(...)],
) -> FileOut:
    folder = get_folder(db, folder_id)
    name = sanitize_filename(file.filename or "file")
    check_upload_target(user, folder, name, size=file.size)
    try:
        blob = storage.save_stream(file.file, max_bytes=max_upload_size(folder))
    except storage.UploadTooLargeError:
        raise _too_large() from None
    return publish_upload(db, request, user, folder, name, blob)


@router.put(
    "/folders/{folder_id}/upload-raw",
    response_model=FileOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_file_raw(
    folder_id: int,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    filename: str = Query(..., min_length=1, description="Original file name"),
) -> FileOut:
    """Fast path for small files: the raw request body goes straight to storage in one write.

    Large files use the resumable ``/uploads`` endpoints instead.
    """
    folder = get_folder(db, folder_id)
    name = sanitize_filename(filename)
    declared = request.headers.get("content-length", "")
    check_upload_target(user, folder, name, size=int(declared) if declared.isdigit() else None)
    limit = max_upload_size(folder)
    db.commit()  # release the pooled DB connection for the length of the transfer
    try:
        blob = await storage.save_async_stream(request.stream(), max_bytes=limit)
    except storage.UploadTooLargeError:
        raise _too_large() from None
    except ClientDisconnect:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Interrupted") from None
    return publish_upload(db, request, user, folder, name, blob)


def publish_upload(
    db: DbSession,
    request: Request,
    user: User,
    folder: Folder,
    name: str,
    blob: storage.StoredBlob,
) -> FileOut:
    """Record a stored blob in the folder tree, then log, mirror and announce it."""
    try:
        stored, created = files_service.record_uploaded_blob(db, user, folder, name, blob)
        audit.record(
            db,
            category=LogCategory.FILE,
            action="upload",
            user_id=user.id,
            target_type="file",
            target_id=stored.id,
            request=request,
            new_value={"size": stored.size_bytes, "version": stored.current_version},
            message=f"{'Uploaded' if created else 'Updated'} {stored.name}",
        )
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_blob(blob.storage_key)  # nothing references it; don't leak the space
        raise
    # Real-time copy to the secure mirror drive (queued; never delays this response).
    mirror_service.notify_stored(stored.storage_key, "storage")
    hub.push(
        "file_uploaded",
        title="File uploaded",
        message=f"{user.display_name} uploaded “{stored.name}” to {folder.name}.",
        require_permission=Permission.MANAGE_SERVER,
        data={"file_id": stored.id, "folder_id": folder.id},
    )
    return FileOut.from_file(stored)


def max_upload_size(folder: Folder) -> int:
    return folder.upload_limit_bytes or get_settings().max_upload_bytes


def _too_large() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        detail="File exceeds the allowed size for this folder",
    )


def check_upload_target(user: User, folder: Folder, name: str, *, size: int | None) -> None:
    """Every reason to refuse an upload, checked before a single byte is written."""
    permissions.assert_can(user, Permission.UPLOAD, folder)
    _enforce_extension_allowed(folder, name)
    if size is None:
        return
    if size > max_upload_size(folder):
        raise _too_large()
    try:
        storage.ensure_space(size)
    except storage.StorageFullError as exc:
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE, detail=str(exc)
        ) from exc


def _enforce_extension_allowed(folder: Folder, filename: str) -> None:
    allowed = [e.strip().lower() for e in folder.allowed_extensions.split(",") if e.strip()]
    if not allowed:
        return
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type '.{ext}' is not allowed in this folder",
        )


@router.get("/{file_id}/download")
def download_file(
    file_id: int,
    request: Request,
    user: CurrentUser,
    db: DbSession,
    inline: bool = Query(default=False),
) -> FileResponse:
    """Stream a file. ``inline=1`` serves it for in-browser preview instead of forcing a save.

    Every access is recorded (who, when, from which IP) — important for a media channel that
    needs a full trace of who touched valuable files.
    """
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.DOWNLOAD, file.folder)
    try:
        path = storage.blob_path(file.storage_key)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail="File content is missing"
        ) from None

    # Log the access AFTER the response is sent, so a large transfer never waits on a DB write.
    task = None
    if is_new_transfer(request):
        action = "preview" if inline else "download"
        task = BackgroundTask(
            _audit_file_access, user.id, file.id, file.name, action, client_ip(request)
        )
    name, mime = file.name, file.mime_type
    db.close()  # don't hold a pooled DB connection for the length of the transfer
    return file_response(path, name=name, mime_type=mime, inline=inline, background=task)


def _audit_file_access(
    user_id: int, file_id: int, file_name: str, action: str, ip: str | None
) -> None:
    with SessionLocal() as db:
        db.add(
            AuditLog(
                category=LogCategory.FILE,
                action=action,
                user_id=user_id,
                target_type="file",
                target_id=str(file_id),
                ip_address=ip,
                message=f"{'Previewed' if action == 'preview' else 'Downloaded'} {file_name}",
            )
        )
        db.commit()


# ── file metadata / versions ─────────────────────────────────────────────────


@router.get("/{file_id}", response_model=FileDetail)
def get_file(file_id: int, user: CurrentUser, db: DbSession) -> FileDetail:
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.VIEW, file.folder)
    versions = sorted(file.versions, key=lambda v: v.version_number, reverse=True)
    return FileDetail(
        file=FileOut.from_file(file),
        versions=[FileVersionOut.from_version(v) for v in versions],
    )


@router.patch("/{file_id}", response_model=FileOut)
def update_file(
    file_id: int, payload: UpdateFileRequest, request: Request, user: CurrentUser, db: DbSession
) -> FileOut:
    file = _get_file(db, file_id)

    if payload.name is not None:
        permissions.assert_can(user, Permission.RENAME, file.folder)
        new_name = sanitize_filename(payload.name)
        if _file_name_taken(db, file.folder_id, new_name, exclude_id=file.id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Name already in use")
        file.name = new_name
        file.extension = new_name.rsplit(".", 1)[-1].lower() if "." in new_name else ""

    if payload.folder_id is not None and payload.folder_id != file.folder_id:
        permissions.assert_can(user, Permission.MOVE, file.folder)
        target = get_folder(db, payload.folder_id)
        permissions.assert_can(user, Permission.UPLOAD, target)
        if _file_name_taken(db, target.id, file.name, exclude_id=file.id):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Name already in use in target"
            )
        file.folder_id = target.id

    db.flush()
    audit.record(
        db,
        category=LogCategory.FILE,
        action="file_update",
        user_id=user.id,
        target_type="file",
        target_id=file.id,
        request=request,
        message=f"Updated {file.name}",
    )
    db.commit()
    return FileOut.from_file(file)


def _file_name_taken(db: DbSession, folder_id: int, name: str, *, exclude_id: int) -> bool:
    return (
        db.scalar(
            select(FileModel).where(
                FileModel.folder_id == folder_id,
                FileModel.name == name,
                FileModel.id != exclude_id,
                FileModel.deleted_at.is_(None),
            )
        )
        is not None
    )


@router.delete("/{file_id}", response_model=MessageResponse)
def delete_file(
    file_id: int, request: Request, user: CurrentUser, db: DbSession
) -> MessageResponse:
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.DELETE, file.folder)

    name = file.name
    trash_service.move_to_trash(file)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="delete",
        user_id=user.id,
        target_type="file",
        target_id=file.id,
        request=request,
        message=f"Deleted {name}",
    )
    db.commit()
    return MessageResponse(message=f"Moved '{name}' to trash")


@router.post("/{file_id}/versions/{version_id}/restore", response_model=FileOut)
def restore_version(
    file_id: int, version_id: int, request: Request, user: CurrentUser, db: DbSession
) -> FileOut:
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.RESTORE_VERSION, file.folder)
    version = db.get(FileVersion, version_id)
    if version is None or version.file_id != file.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found")

    files_service.restore_version(db, user, file, version)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="version_restore",
        user_id=user.id,
        target_type="file",
        target_id=file.id,
        request=request,
        message=f"Restored {file.name} to version {version.version_number}",
    )
    db.commit()
    mirror_service.notify_stored(file.storage_key, "storage")
    return FileOut.from_file(file)
