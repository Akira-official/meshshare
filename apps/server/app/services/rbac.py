"""Role-hierarchy helpers and the assignable-permission catalog.

These guardrails stop privilege escalation: an administrator can only manage users and roles
that sit *below* their own highest role rank, and can only grant ADMINISTRATOR if they hold
it themselves. The Owner (ADMINISTRATOR) is exempt from the rank checks.
"""

from __future__ import annotations

from fastapi import HTTPException, status

from app.models.enums import Permission
from app.models.user import Role, User
from app.schemas.admin import PermissionInfo


def is_admin(user: User) -> bool:
    return Permission.ADMINISTRATOR in user.effective_permissions


def max_rank(user: User) -> int:
    return max((role.rank for role in user.roles), default=-1)


def assert_can_manage_rank(actor: User, target_rank: int) -> None:
    """Actor may only act on subjects strictly below their own rank (Owner exempt)."""
    if is_admin(actor):
        return
    if max_rank(actor) <= target_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot manage a role or user at or above your own role rank.",
        )


def assert_can_assign_roles(actor: User, roles: list[Role]) -> None:
    """Prevent assigning roles above the actor, or granting ADMINISTRATOR without holding it."""
    if is_admin(actor):
        return
    actor_rank = max_rank(actor)
    for role in roles:
        if role.rank >= actor_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You cannot assign the '{role.name}' role (rank too high).",
            )
        if Permission.ADMINISTRATOR in role.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only an administrator can assign administrator roles.",
            )


def assert_can_set_permissions(actor: User, permissions: Permission) -> None:
    """A non-admin may not create/edit a role that grants ADMINISTRATOR."""
    if is_admin(actor):
        return
    if Permission.ADMINISTRATOR in permissions:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an administrator can grant the ADMINISTRATOR permission.",
        )


# Catalog powering the role-editor UI: every assignable permission, grouped and labelled.
PERMISSION_CATALOG: list[PermissionInfo] = [
    PermissionInfo(key="VIEW", label="View", group="Files"),
    PermissionInfo(key="UPLOAD", label="Upload", group="Files"),
    PermissionInfo(key="DOWNLOAD", label="Download", group="Files"),
    PermissionInfo(key="DELETE", label="Delete", group="Files"),
    PermissionInfo(key="RENAME", label="Rename", group="Files"),
    PermissionInfo(key="MOVE", label="Move", group="Files"),
    PermissionInfo(key="COPY", label="Copy", group="Files"),
    PermissionInfo(key="SHARE", label="Share", group="Files"),
    PermissionInfo(key="COMMENT", label="Comment", group="Files"),
    PermissionInfo(key="RESTORE_VERSION", label="Restore version", group="Files"),
    PermissionInfo(key="CREATE_FOLDER", label="Create folder", group="Folders"),
    PermissionInfo(key="DELETE_FOLDER", label="Delete folder", group="Folders"),
    PermissionInfo(key="MANAGE_USERS", label="Manage users", group="Administration"),
    PermissionInfo(key="MANAGE_ROLES", label="Manage roles", group="Administration"),
    PermissionInfo(key="MANAGE_PERMISSIONS", label="Manage permissions", group="Administration"),
    PermissionInfo(key="MANAGE_STORAGE", label="Manage storage", group="Administration"),
    PermissionInfo(key="MANAGE_SERVER", label="Manage server", group="Administration"),
    PermissionInfo(key="MANAGE_BACKUP", label="Manage backup", group="Administration"),
    PermissionInfo(key="MANAGE_DEVICES", label="Approve devices", group="Administration"),
    PermissionInfo(key="VIEW_MONITORING", label="View monitoring", group="Administration"),
    PermissionInfo(key="ADMINISTRATOR", label="Administrator (all permissions)", group="Super"),
]
