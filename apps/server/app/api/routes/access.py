"""Folder access rules (who can open a folder, and whether they can change things in it)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.api.deps import DbSession, require_permission
from app.api.routes.files import get_folder
from app.models.enums import LogCategory, Permission
from app.models.storage import Folder
from app.models.user import User
from app.services import access_service, audit, permissions
from app.services.access_service import AccessError, Grant

router = APIRouter(prefix="/files/folders/{folder_id}/access", tags=["files"])

RequireManagePermissions = Depends(require_permission(Permission.MANAGE_PERMISSIONS))


class GrantModel(BaseModel):
    kind: Literal["role", "user"]
    id: int
    level: Literal["view", "edit"]


class Candidate(BaseModel):
    kind: Literal["role", "user"]
    id: int
    name: str
    detail: str


class FolderAccessOut(BaseModel):
    restricted: bool
    grants: list[GrantModel]
    # Name of the parent whose rule applies when this folder has none of its own.
    inherited_from: str | None
    candidates: list[Candidate]


class FolderAccessUpdate(BaseModel):
    restricted: bool
    grants: list[GrantModel] = Field(default_factory=list, max_length=500)


def _out(db: DbSession, folder: Folder) -> FolderAccessOut:
    rule = permissions.nearest_restricting(folder)
    roles, users = access_service.candidates(db)
    return FolderAccessOut(
        restricted=rule is folder,
        grants=[
            GrantModel(kind=g.kind, id=g.id, level=g.level)
            for g in access_service.grants_of(folder)
        ],
        inherited_from=rule.name if rule is not None and rule is not folder else None,
        candidates=[
            *(Candidate(kind="role", id=r.id, name=r.name, detail="Role") for r in roles),
            *(
                Candidate(kind="user", id=u.id, name=u.display_name, detail=u.username)
                for u in users
            ),
        ],
    )


@router.get("", response_model=FolderAccessOut)
def get_access(
    folder_id: int, db: DbSession, actor: User = RequireManagePermissions
) -> FolderAccessOut:
    folder = get_folder(db, folder_id)
    permissions.assert_can(actor, Permission.VIEW, folder)
    return _out(db, folder)


@router.put("", response_model=FolderAccessOut)
def set_access(
    folder_id: int,
    payload: FolderAccessUpdate,
    request: Request,
    db: DbSession,
    actor: User = RequireManagePermissions,
) -> FolderAccessOut:
    folder = get_folder(db, folder_id)
    permissions.assert_can(actor, Permission.VIEW, folder)
    try:
        access_service.set_access(
            db,
            actor,
            folder,
            restricted=payload.restricted,
            grants=[Grant(g.kind, g.id, g.level) for g in payload.grants],
        )
    except AccessError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    count = len(folder.permissions)
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="folder_access",
        user_id=actor.id,
        target_type="folder",
        target_id=folder.id,
        request=request,
        message=(
            f"Limited who can open {folder.name} ({count} on the list)"
            if payload.restricted
            else f"Removed the limit on who can open {folder.name}"
        ),
    )
    db.commit()
    return _out(db, folder)
