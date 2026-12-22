"""Who may use a folder: the simple, two-level view of folder grants that the UI edits.

A restricted folder is open only to the listed roles and people (and administrators). The rule
covers everything inside it, until a subfolder sets a rule of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.models.enums import READ_ONLY_PERMISSIONS, Permission
from app.models.storage import Folder, FolderPermission
from app.models.user import Role, User
from app.services import permissions
from app.services.rbac import is_admin

Level = Literal["view", "edit"]
Kind = Literal["role", "user"]

LEVELS: dict[Level, Permission] = {
    "view": READ_ONLY_PERMISSIONS,
    "edit": READ_ONLY_PERMISSIONS
    | Permission.UPLOAD
    | Permission.DELETE
    | Permission.RENAME
    | Permission.MOVE
    | Permission.COPY
    | Permission.SHARE
    | Permission.RESTORE_VERSION
    | Permission.CREATE_FOLDER
    | Permission.DELETE_FOLDER,
}


class AccessError(Exception):
    """The requested rule can't be applied; the message is safe to show."""


@dataclass(frozen=True)
class Grant:
    kind: Kind
    id: int
    level: Level


def grants_of(folder: Folder) -> list[Grant]:
    result: list[Grant] = []
    for g in folder.permissions:
        editable = not g.read_only and bool(g.permissions & ~READ_ONLY_PERMISSIONS)
        level: Level = "edit" if editable else "view"
        if g.role_id is not None:
            result.append(Grant("role", g.role_id, level))
        elif g.user_id is not None:
            result.append(Grant("user", g.user_id, level))
    return result


def set_access(
    db: OrmSession, actor: User, folder: Folder, *, restricted: bool, grants: list[Grant]
) -> None:
    """Replace the folder's own rule. ``restricted=False`` returns it to its parent's rule."""
    before = {(g.kind, g.id): g.level for g in grants_of(folder)}
    held = permissions.folder_access(actor, folder)
    wanted = {(g.kind, g.id): g.level for g in grants} if restricted else {}

    for (kind, target), level in wanted.items():
        if db.get(Role if kind == "role" else User, target) is None:
            raise AccessError("Someone on the list no longer exists. Reload and try again.")
        # Nobody can hand out more than they hold themselves.
        if before.get((kind, target)) != level and LEVELS[level] & ~held:
            raise AccessError("You can't give others more access than you have here.")

    folder.is_restricted = restricted
    folder.permissions.clear()
    db.flush()  # delete old rows first; the unique constraint would reject re-adding them
    for (kind, target), level in wanted.items():
        folder.permissions.append(
            FolderPermission(
                role_id=target if kind == "role" else None,
                user_id=target if kind == "user" else None,
                permissions_bits=int(LEVELS[level]),
                read_only=level == "view",
            )
        )
    db.flush()
    after = permissions.folder_access(actor, folder)
    if not is_admin(actor) and held & ~after:
        raise AccessError("That would reduce your own access. Ask an administrator to do it.")


def candidates(db: OrmSession) -> tuple[list[Role], list[User]]:
    """Roles and people that can be put on a list. Administrators always have access anyway."""
    roles = db.scalars(select(Role).order_by(Role.rank.desc())).all()
    users = db.scalars(select(User).order_by(User.display_name)).all()
    return (
        [r for r in roles if Permission.ADMINISTRATOR not in r.permissions],
        [u for u in users if not is_admin(u)],
    )
