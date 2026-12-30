"""The permission engine for the file tree.

Effective permissions on a folder combine three layers:

1. **Global** role permissions (the user's baseline capabilities).
2. **Folder grants** (``FolderPermission``) which, when present on a folder, *restrict* access
   to matching roles/users and define what they may do there. Grants inherit down the tree:
   a folder without its own grants inherits the nearest ancestor's restriction.
3. **Folder flags**: ``is_read_only`` clamps to read permissions; ``is_hidden`` conceals a
   folder from users without an explicit grant.

Administrators bypass all of this, except that a drive shared in place is read-only for everyone.
"""

from __future__ import annotations

from fastapi import HTTPException, status

from app.models.enums import READ_ONLY_PERMISSIONS, Permission
from app.models.storage import Folder
from app.models.user import User
from app.services.rbac import is_admin


def nearest_restricting(folder: Folder) -> Folder | None:
    """Nearest folder in the self→root chain that defines its own grants, if any."""
    node: Folder | None = folder
    while node is not None:
        # The flag outlives the grants: deleting the last listed role or user must leave the folder
        # closed, not open it to everyone.
        if node.is_restricted or node.permissions:
            return node
        node = node.parent
    return None


def folder_access(user: User, folder: Folder) -> Permission:
    """Effective permissions the user holds on ``folder`` (``NONE`` = no access / hidden)."""
    if is_admin(user):
        # A drive shared in place is never changed through Mesh Share, not even by an owner. This
        # also keeps uploads and folders from being filed under it, where nobody would see them.
        return READ_ONLY_PERMISSIONS if folder.external_path else Permission.all()

    restricting = nearest_restricting(folder)
    if restricting is None:
        eff = user.effective_permissions
    else:
        role_ids = {r.id for r in user.roles}
        grants = [
            g for g in restricting.permissions if g.role_id in role_ids or g.user_id == user.id
        ]
        if not grants:
            return Permission.NONE
        eff = Permission.NONE
        for grant in grants:
            granted = grant.permissions
            if grant.read_only:
                granted &= READ_ONLY_PERMISSIONS
            eff |= granted

    if folder.is_read_only or folder.external_path:
        eff &= READ_ONLY_PERMISSIONS
    if folder.is_hidden and restricting is None:
        # Hidden with no explicit grant anywhere in the chain -> invisible to this user.
        return Permission.NONE
    return eff


def can(user: User, permission: Permission, folder: Folder) -> bool:
    return permission in folder_access(user, folder)


def assert_can(user: User, permission: Permission, folder: Folder) -> None:
    if not can(user, permission, folder):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have '{permission.name}' permission on this folder.",
        )


def is_visible(user: User, folder: Folder) -> bool:
    """Whether the folder should appear in listings for this user."""
    return Permission.VIEW in folder_access(user, folder)
