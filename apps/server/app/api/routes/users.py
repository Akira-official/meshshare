"""User administration endpoints (all require MANAGE_USERS)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select

from app.api.deps import DbSession, require_permission
from app.core.security import hash_password
from app.models.enums import LogCategory, Permission
from app.models.storage import File, FileVersion
from app.models.user import Role, User
from app.schemas.admin import AdminPasswordReset, UserCreate, UserUpdate
from app.schemas.auth import MessageResponse, UserOut
from app.services import audit, auth_service, rbac

router = APIRouter(prefix="/users", tags=["users"])

RequireManageUsers = Depends(require_permission(Permission.MANAGE_USERS))


def _load_roles(db: DbSession, role_ids: list[int]) -> list[Role]:
    if not role_ids:
        return []
    roles = db.scalars(select(Role).where(Role.id.in_(role_ids))).all()
    found = {r.id for r in roles}
    missing = set(role_ids) - found
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role id(s): {sorted(missing)}",
        )
    return list(roles)


def _get_user_or_404(db: DbSession, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: DbSession, _actor: User = RequireManageUsers) -> list[UserOut]:
    users = db.scalars(select(User).order_by(User.created_at)).all()
    used = _storage_used(db)
    return [UserOut.from_user(u, storage_used=used.get(u.id, 0)) for u in users]


def _storage_used(db: DbSession) -> dict[int, int]:
    """Bytes on disk per file owner, counting older versions and trashed files."""
    current = select(File.owner_id, func.sum(File.size_bytes)).group_by(File.owner_id)
    older = (
        select(File.owner_id, func.sum(FileVersion.size_bytes))
        .join(File, FileVersion.file_id == File.id)
        .group_by(File.owner_id)
    )
    totals: dict[int, int] = {}
    for query in (current, older):
        for owner_id, size in db.execute(query).tuples():
            if owner_id is not None:
                totals[owner_id] = totals.get(owner_id, 0) + int(size or 0)
    return totals


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate, request: Request, db: DbSession, actor: User = RequireManageUsers
) -> UserOut:
    if db.scalar(select(User).where(User.username == payload.username)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")

    roles = _load_roles(db, payload.role_ids)
    rbac.assert_can_assign_roles(actor, roles)

    user = User(
        username=payload.username,
        display_name=payload.display_name,
        password_hash=hash_password(payload.password),
        email=payload.email,
        department=payload.department,
        employee_id=payload.employee_id,
        storage_quota_bytes=payload.storage_quota_bytes,
        roles=roles,
    )
    db.add(user)
    db.flush()
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="user_create",
        user_id=actor.id,
        target_type="user",
        target_id=user.id,
        request=request,
        new_value={"username": user.username, "roles": [r.name for r in roles]},
        message=f"Created user {user.username}",
    )
    db.commit()
    return UserOut.from_user(user)


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: DbSession, _actor: User = RequireManageUsers) -> UserOut:
    return UserOut.from_user(_get_user_or_404(db, user_id))


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    db: DbSession,
    actor: User = RequireManageUsers,
) -> UserOut:
    user = _get_user_or_404(db, user_id)
    # Cannot manage a user who outranks you.
    rbac.assert_can_manage_rank(actor, rbac.max_rank(user))

    if payload.display_name is not None:
        user.display_name = payload.display_name
    if payload.email is not None:
        user.email = payload.email or None
    if payload.department is not None:
        user.department = payload.department or None
    if payload.employee_id is not None:
        user.employee_id = payload.employee_id or None
    if payload.storage_quota_bytes is not None:
        user.storage_quota_bytes = payload.storage_quota_bytes
    if payload.status is not None:
        if user.id == actor.id and payload.status.value != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot disable your own account",
            )
        user.status = payload.status
    if payload.role_ids is not None:
        roles = _load_roles(db, payload.role_ids)
        rbac.assert_can_assign_roles(actor, roles)
        user.roles = roles

    db.flush()
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="user_update",
        user_id=actor.id,
        target_type="user",
        target_id=user.id,
        request=request,
        message=f"Updated user {user.username}",
    )
    db.commit()
    return UserOut.from_user(user)


@router.post("/{user_id}/password", response_model=MessageResponse)
def reset_password(
    user_id: int,
    payload: AdminPasswordReset,
    request: Request,
    db: DbSession,
    actor: User = RequireManageUsers,
) -> MessageResponse:
    user = _get_user_or_404(db, user_id)
    rbac.assert_can_manage_rank(actor, rbac.max_rank(user))
    user.password_hash = hash_password(payload.new_password)
    # Force re-login everywhere for the affected user.
    auth_service.revoke_all_sessions(db, user.id)
    audit.record(
        db,
        category=LogCategory.AUTH,
        action="password_reset",
        user_id=actor.id,
        target_type="user",
        target_id=user.id,
        request=request,
        message=f"Reset password for {user.username}",
    )
    db.commit()
    return MessageResponse(message=f"Password reset for {user.username}")


@router.delete("/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: int, request: Request, db: DbSession, actor: User = RequireManageUsers
) -> MessageResponse:
    user = _get_user_or_404(db, user_id)
    if user.id == actor.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot delete your own account"
        )
    rbac.assert_can_manage_rank(actor, rbac.max_rank(user))

    # Never allow removing the last account that can administer the server.
    if Permission.ADMINISTRATOR in user.effective_permissions:
        admins = db.scalars(select(User)).all()
        remaining_admins = [
            u
            for u in admins
            if u.id != user.id and Permission.ADMINISTRATOR in u.effective_permissions
        ]
        if not remaining_admins:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot delete the last administrator account",
            )

    username = user.username
    db.delete(user)
    audit.record(
        db,
        category=LogCategory.PERMISSION,
        action="user_delete",
        user_id=actor.id,
        target_type="user",
        target_id=user_id,
        request=request,
        message=f"Deleted user {username}",
    )
    db.commit()
    return MessageResponse(message=f"Deleted user {username}")
