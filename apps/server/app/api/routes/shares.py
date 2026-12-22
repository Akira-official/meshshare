"""Share-link endpoints.

Two groups:
* **Management** (authenticated, needs SHARE on the file's folder): create / list / revoke links.
* **Public** (no auth): view a link's conditions, authorize with a password, and download —
  every condition (password, expiry, download limit) re-checked at each step.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from starlette.background import BackgroundTask

from app.api.deps import CurrentUser, DbSession
from app.api.fileresponse import file_response, is_new_transfer
from app.core.database import SessionLocal
from app.core.net import client_ip
from app.core.ratelimit import share_rate_limiter
from app.models.enums import LogCategory, Permission
from app.models.log import AuditLog
from app.models.share import ShareLink
from app.models.storage import File as FileModel
from app.schemas.auth import MessageResponse
from app.schemas.share import (
    ShareAuthorizeOut,
    ShareAuthorizeRequest,
    ShareCreate,
    ShareOut,
    SharePublicOut,
)
from app.services import audit, files_service, permissions, share_service, storage
from app.services.notifications import hub
from app.services.rbac import is_admin

router = APIRouter(tags=["shares"])


def _get_file(db: DbSession, file_id: int) -> FileModel:
    file = db.get(FileModel, file_id)
    if file is None or not files_service.is_available(db, file):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return file


# ── management ────────────────────────────────────────────────────────────────


@router.post(
    "/files/{file_id}/shares", response_model=ShareOut, status_code=status.HTTP_201_CREATED
)
def create_share(
    file_id: int, payload: ShareCreate, request: Request, user: CurrentUser, db: DbSession
) -> ShareOut:
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.SHARE, file.folder)

    share = share_service.create_share(
        db,
        file,
        created_by=user.id,
        password=payload.password,
        expires_in_hours=payload.expires_in_hours,
        max_downloads=payload.max_downloads,
        allow_download=payload.allow_download,
        note=payload.note,
    )
    audit.record(
        db,
        category=LogCategory.FILE,
        action="share_create",
        user_id=user.id,
        target_type="file",
        target_id=file.id,
        request=request,
        message=f"Created share link for {file.name}",
    )
    db.commit()
    hub.push(
        "share_created",
        title="Share link created",
        message=f"{user.display_name} shared “{file.name}”.",
        require_permission=Permission.MANAGE_SERVER,
    )
    return ShareOut.from_share(share)


@router.get("/files/{file_id}/shares", response_model=list[ShareOut])
def list_file_shares(file_id: int, user: CurrentUser, db: DbSession) -> list[ShareOut]:
    file = _get_file(db, file_id)
    permissions.assert_can(user, Permission.SHARE, file.folder)
    shares = db.scalars(
        select(ShareLink).where(ShareLink.file_id == file_id).order_by(ShareLink.created_at.desc())
    ).all()
    return [ShareOut.from_share(s) for s in shares]


@router.get("/shares", response_model=list[ShareOut])
def list_my_shares(user: CurrentUser, db: DbSession) -> list[ShareOut]:
    query = select(ShareLink).order_by(ShareLink.created_at.desc())
    if not is_admin(user):
        query = query.where(ShareLink.created_by == user.id)
    return [ShareOut.from_share(s) for s in db.scalars(query).all()]


@router.delete("/shares/{share_id}", response_model=MessageResponse)
def revoke_share(
    share_id: int, request: Request, user: CurrentUser, db: DbSession
) -> MessageResponse:
    share = db.get(ShareLink, share_id)
    if share is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found")
    if share.created_by != user.id and not is_admin(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your share link")
    share_service.revoke(db, share)
    audit.record(
        db,
        category=LogCategory.FILE,
        action="share_revoke",
        user_id=user.id,
        target_type="file",
        target_id=share.file_id,
        request=request,
        message="Revoked a share link",
    )
    db.commit()
    return MessageResponse(message="Share link revoked")


# ── public (no auth) ──────────────────────────────────────────────────────────


def _get_public_share(db: DbSession, token: str) -> ShareLink:
    share = share_service.get_share(db, token)
    # Treat missing, revoked and trashed identically (don't reveal that a link ever existed).
    if (
        share is None
        or share_service.is_revoked(share)
        or not files_service.is_available(db, share.file)
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return share


@router.get("/share/{token}", response_model=SharePublicOut)
def public_share_info(token: str, db: DbSession) -> SharePublicOut:
    share = _get_public_share(db, token)
    file = share.file
    return SharePublicOut(
        file_name=file.name if file else "",
        size_bytes=file.size_bytes if file else 0,
        mime_type=file.mime_type if file else "application/octet-stream",
        requires_password=share.has_password,
        allow_download=share.allow_download,
        is_expired=share_service.is_expired(share),
        is_revoked=False,
        downloads_left=share_service.downloads_left(share),
    )


@router.post("/share/{token}/authorize", response_model=ShareAuthorizeOut)
def authorize_share(
    token: str, payload: ShareAuthorizeRequest, request: Request, db: DbSession
) -> ShareAuthorizeOut:
    share = _get_public_share(db, token)
    ip = client_ip(request)
    throttle_key = f"{ip}:{token}"

    retry_after = share_rate_limiter.retry_after(throttle_key)
    if retry_after > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )

    if share_service.is_expired(share):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This link has expired")
    if share_service.downloads_left(share) == 0:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail="This link's download limit is reached"
        )

    if not share_service.check_password(share, payload.password):
        share_rate_limiter.register_failure(throttle_key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect password")

    share_rate_limiter.reset(throttle_key)
    return ShareAuthorizeOut(
        download_token=share_service.make_download_token(share),
        expires_in=share_service.DOWNLOAD_TOKEN_TTL,
    )


def _audit_share_access(file_id: int, action: str, ip: str | None) -> None:
    """Write the access log after the response is sent (keeps big transfers off the log write)."""
    with SessionLocal() as db:
        db.add(
            AuditLog(
                category=LogCategory.FILE,
                action=action,
                user_id=None,
                target_type="file",
                target_id=str(file_id),
                ip_address=ip,
                message=f"Share {action.split('_')[-1]} of file {file_id}",
            )
        )
        db.commit()


@router.get("/share/{token}/download")
def download_share(
    token: str,
    request: Request,
    db: DbSession,
    t: str = Query(..., description="Short-lived download token from /authorize"),
    inline: bool = Query(default=False),
) -> FileResponse:
    share = _get_public_share(db, token)
    if not share_service.verify_download_token(t, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired download token"
        )
    if share_service.is_expired(share):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="This link has expired")

    file = share.file
    if file is None or not files_service.is_available(db, file):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="File is no longer available")

    # Actual downloads consume a slot atomically; inline previews do not count against the limit.
    if not inline:
        if not share.allow_download:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="This link is view-only"
            )
        if not share_service.consume_download_slot(db, share):
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Download limit reached")

    try:
        path = storage.blob_path(file.storage_key)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_410_GONE, detail="File content is missing"
        ) from None

    action = "share_preview" if inline else "share_download"
    task = None
    if is_new_transfer(request):
        task = BackgroundTask(_audit_share_access, file.id, action, client_ip(request))
    name, mime = file.name, file.mime_type
    db.close()  # don't hold a pooled DB connection for the length of the transfer
    return file_response(path, name=name, mime_type=mime, inline=inline, background=task)
