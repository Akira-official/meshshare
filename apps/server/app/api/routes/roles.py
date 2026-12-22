"""Role administration endpoints.

Listing roles and the permission catalog is available to any authenticated user (needed to
render pickers). Creating, editing and deleting roles requires MANAGE_ROLES. Default system
roles are protected: their name/rank/permissions are locked and they cannot be deleted.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, require_permission
from app.models.enums import LogCategory, Permission, permission_names, permissions_from_names
from app.models.user import Role, User
from app.schemas.admin import PermissionInfo, RoleCreate, RoleUpdate
from app.schemas.auth import MessageResponse, RoleOut
from app.services import audit, rbac

router = APIRouter(prefix="/roles", tags=["roles"])

RequireManageRoles = Depends(require_permission(Permission.MANAGE_ROLES))


def _get_role_or_404(db: DbSession, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")
    return role


@router.get("", response_model=list[RoleOut])
def list_roles(db: DbSession, _user: CurrentUser) -> list[RoleOut]:
    roles = db.scalars(select(Role).order_by(Role.rank.desc())).all()
    return [RoleOut.from_role(r) for r in roles]


@router.get("/permissions/catalog", response_model=list[PermissionInfo])
def permission_catalog(_user: CurrentUser) -> list[PermissionInfo]:
    return rbac.PERMISSION_CATALOG


@router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleCreate, request: Request, db: DbSession, actor: User = RequireManageRoles
) -> RoleOut:
    if db.scalar(select(Role).where(Role.name == payload.name)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Role name already exists")

    try:
        permissions = permissions_from_names(payload.permissions)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    rbac.assert_can_manage_rank(actor, payload.rank)
    rbac.assert_can_set_permissions(actor, permissions)

    role = Role(
        name=payload.name,
        description=payload.description,
        color=payload.color,
        rank=payload.rank,
        is_system=False,
    )
    role.permissions = permissions
    db.add(role)
    db.flush()
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="role_create",
        user_id=actor.id,
        target_type="role",
        target_id=role.id,
        request=request,
        new_value={"name": role.name, "permissions": permission_names(permissions)},
        message=f"Created role {role.name}",
    )
    db.commit()
    return RoleOut.from_role(role)


@router.patch("/{role_id}", response_model=RoleOut)
def update_role(
    role_id: int,
    payload: RoleUpdate,
    request: Request,
    db: DbSession,
    actor: User = RequireManageRoles,
) -> RoleOut:
    role = _get_role_or_404(db, role_id)
    old = {"permissions": permission_names(role.permissions), "rank": role.rank}

    # Description and color are always editable; structural fields are locked on system roles.
    if payload.description is not None:
        role.description = payload.description
    if payload.color is not None:
        role.color = payload.color

    structural = (
        payload.name is not None or payload.rank is not None or payload.permissions is not None
    )
    if structural and role.is_system:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="System roles cannot have their name, rank or permissions changed.",
        )

    if payload.name is not None:
        if db.scalar(select(Role).where(Role.name == payload.name, Role.id != role.id)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Role name already exists"
            )
        role.name = payload.name
    if payload.rank is not None:
        rbac.assert_can_manage_rank(actor, payload.rank)
        role.rank = payload.rank
    if payload.permissions is not None:
        try:
            permissions = permissions_from_names(payload.permissions)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        rbac.assert_can_set_permissions(actor, permissions)
        role.permissions = permissions

    db.flush()
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="role_update",
        user_id=actor.id,
        target_type="role",
        target_id=role.id,
        request=request,
        old_value=old,
        new_value={"permissions": permission_names(role.permissions), "rank": role.rank},
        message=f"Updated role {role.name}",
    )
    db.commit()
    return RoleOut.from_role(role)


@router.delete("/{role_id}", response_model=MessageResponse)
def delete_role(
    role_id: int, request: Request, db: DbSession, actor: User = RequireManageRoles
) -> MessageResponse:
    role = _get_role_or_404(db, role_id)
    if role.is_system:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="System roles cannot be deleted"
        )
    rbac.assert_can_manage_rank(actor, role.rank)
    if role.members:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role is assigned to {len(role.members)} user(s). Reassign them first.",
        )

    name = role.name
    db.delete(role)
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="role_delete",
        user_id=actor.id,
        target_type="role",
        target_id=role_id,
        request=request,
        message=f"Deleted role {name}",
    )
    db.commit()
    return MessageResponse(message=f"Deleted role {name}")
