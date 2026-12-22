"""Default role catalog and first-run seeding.

On a fresh database we create the seven default roles from the spec and a single Owner
account. The Owner's initial password is randomly generated (never hardcoded), written to
``INITIAL_ADMIN.txt`` in the data directory and logged, so the operator can log in once and
change it. Custom roles and additional users are created later through the UI.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.logging import get_logger
from app.core.paths import get_data_paths
from app.core.security import generate_refresh_token, hash_password
from app.models.enums import Permission, UserStatus
from app.models.user import Role, User

logger = get_logger(__name__)

# File-operation permission bundles, composed into role definitions below.
_FILE_READ = Permission.VIEW | Permission.DOWNLOAD
_FILE_CONTRIBUTE = _FILE_READ | Permission.UPLOAD | Permission.COMMENT | Permission.CREATE_FOLDER
_FILE_EDIT = (
    _FILE_CONTRIBUTE
    | Permission.RENAME
    | Permission.MOVE
    | Permission.COPY
    | Permission.SHARE
    | Permission.RESTORE_VERSION
)
_FILE_FULL = _FILE_EDIT | Permission.DELETE | Permission.DELETE_FOLDER
_ADMIN_MANAGE = (
    Permission.MANAGE_USERS
    | Permission.MANAGE_ROLES
    | Permission.MANAGE_PERMISSIONS
    | Permission.MANAGE_STORAGE
    | Permission.MANAGE_SERVER
    | Permission.MANAGE_BACKUP
    | Permission.MANAGE_DEVICES
    | Permission.VIEW_MONITORING
)


@dataclass(frozen=True)
class RoleSeed:
    name: str
    description: str
    color: str
    rank: int
    permissions: Permission


DEFAULT_ROLES: tuple[RoleSeed, ...] = (
    RoleSeed(
        "Owner",
        "Full control of the server and all data.",
        "#F04747",
        100,
        Permission.ADMINISTRATOR,
    ),
    RoleSeed(
        "Administrator",
        "Manages users, roles, storage and server settings.",
        "#FAA61A",
        90,
        _FILE_FULL | _ADMIN_MANAGE,
    ),
    RoleSeed(
        "Manager",
        "Full file control plus storage and monitoring.",
        "#5865F2",
        70,
        _FILE_FULL | Permission.MANAGE_STORAGE | Permission.VIEW_MONITORING,
    ),
    RoleSeed("HR", "Manages files and folders for their department.", "#3BA55D", 50, _FILE_EDIT),
    RoleSeed("Editor", "Can create, edit and organize files.", "#00A8FC", 40, _FILE_EDIT),
    RoleSeed(
        "Staff",
        "Everyday contributor: view, upload, download, comment.",
        "#747F8D",
        30,
        _FILE_CONTRIBUTE,
    ),
    RoleSeed("Viewer", "Read-only access: view and download.", "#99AAB5", 20, _FILE_READ),
    RoleSeed("Guest", "Minimal access: view only.", "#B9BBBE", 10, Permission.VIEW),
)

DEFAULT_OWNER_USERNAME = "admin"


def seed_roles(db: OrmSession) -> dict[str, Role]:
    """Create any missing default roles. Returns all default roles by name."""
    existing = {r.name: r for r in db.scalars(select(Role)).all()}
    for seed in DEFAULT_ROLES:
        role = existing.get(seed.name)
        if role is None:
            role = Role(
                name=seed.name,
                description=seed.description,
                color=seed.color,
                rank=seed.rank,
                is_system=True,
            )
            role.permissions = seed.permissions
            db.add(role)
            existing[seed.name] = role
    db.flush()
    return existing


def seed_owner(db: OrmSession, roles: dict[str, Role]) -> None:
    """Create the initial Owner account if no users exist yet."""
    if db.scalar(select(User).limit(1)) is not None:
        return

    initial_password = generate_refresh_token()[:20]
    owner = User(
        username=DEFAULT_OWNER_USERNAME,
        display_name="Administrator",
        password_hash=hash_password(initial_password),
        status=UserStatus.ACTIVE,
        roles=[roles["Owner"]],
    )
    db.add(owner)
    db.flush()

    _write_initial_credentials(DEFAULT_OWNER_USERNAME, initial_password)


def _write_initial_credentials(username: str, password: str) -> None:
    creds_file = get_data_paths().root / "INITIAL_ADMIN.txt"
    creds_file.write_text(
        "Mesh Share — initial administrator account\n"
        "===========================================\n"
        f"Username: {username}\n"
        f"Password: {password}\n\n"
        "Log in with these credentials and change the password immediately.\n"
        "Delete this file afterwards.\n",
        encoding="utf-8",
    )
    logger.warning(
        "Created initial admin account '%s'. Credentials written to %s", username, creds_file
    )
