"""Secure mirror-drive endpoints.

Every endpoint requires MANAGE_STORAGE **and** a loopback request — i.e. it can only be used
from the server (admin) PC, never from a LAN browser. The mirror content itself is never served
here; there is intentionally no read/download endpoint for it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import DbSession, require_loopback, require_permission
from app.models.enums import LogCategory, Permission
from app.models.user import User
from app.schemas.mirror import MirrorConfigOut, MirrorConfigUpdate, MirrorResyncResult
from app.services import audit, mirror_service
from app.services.mirror_service import MirrorError

# Both guards apply to every route in this router.
router = APIRouter(
    prefix="/mirror",
    tags=["mirror"],
    dependencies=[Depends(require_loopback)],
)

RequireManageStorage = Depends(require_permission(Permission.MANAGE_STORAGE))


@router.get("", response_model=MirrorConfigOut)
def get_mirror(db: DbSession, _actor: User = RequireManageStorage) -> MirrorConfigOut:
    return MirrorConfigOut.from_config(mirror_service.get_or_create_config(db))


@router.put("", response_model=MirrorConfigOut)
def update_mirror(
    payload: MirrorConfigUpdate, request: Request, db: DbSession, actor: User = RequireManageStorage
) -> MirrorConfigOut:
    try:
        config = mirror_service.update_config(
            db, enabled=payload.enabled, target_path=payload.target_path
        )
    except MirrorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="mirror_update",
        user_id=actor.id,
        target_type="mirror",
        request=request,
        message=(
            f"Mirror {'enabled' if config.enabled else 'disabled'}"
            + (f" → {config.target_path}" if config.target_path else "")
        ),
    )
    db.commit()
    return MirrorConfigOut.from_config(config)


@router.post("/resync", response_model=MirrorResyncResult)
def resync_mirror(
    request: Request, db: DbSession, actor: User = RequireManageStorage
) -> MirrorResyncResult:
    try:
        result = mirror_service.full_resync(db)
    except MirrorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    audit.record(
        db,
        category=LogCategory.SERVER,
        action="mirror_resync",
        user_id=actor.id,
        target_type="mirror",
        request=request,
        message=f"Mirror resync copied {result['files_copied']} files",
    )
    db.commit()
    return MirrorResyncResult(**result)
