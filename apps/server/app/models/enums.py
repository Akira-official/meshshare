"""Enumerations shared across models.

Permissions use a Discord-style bitwise model (per the spec's "Discord Role System"): each
capability is one bit, a role stores the OR of its bits as a single integer, and access
checks are fast bitwise AND operations. ``ADMINISTRATOR`` implies every permission.
"""

from __future__ import annotations

from enum import IntFlag, StrEnum


class Permission(IntFlag):
    """Granular capabilities. Stored as the combined integer value on roles/grants."""

    NONE = 0

    # ── File & folder operations ──────────────────────────────────────────────
    VIEW = 1 << 0
    UPLOAD = 1 << 1
    DOWNLOAD = 1 << 2
    DELETE = 1 << 3
    RENAME = 1 << 4
    MOVE = 1 << 5
    COPY = 1 << 6
    SHARE = 1 << 7
    COMMENT = 1 << 8
    RESTORE_VERSION = 1 << 9
    CREATE_FOLDER = 1 << 10
    DELETE_FOLDER = 1 << 11

    # ── Administration ────────────────────────────────────────────────────────
    MANAGE_USERS = 1 << 20
    MANAGE_ROLES = 1 << 21
    MANAGE_PERMISSIONS = 1 << 22
    MANAGE_STORAGE = 1 << 23
    MANAGE_SERVER = 1 << 24
    MANAGE_BACKUP = 1 << 25
    MANAGE_DEVICES = 1 << 26  # approve/block devices allowed onto the network
    VIEW_MONITORING = 1 << 27  # view live host metrics (CPU/RAM/disk/temperature)

    # ── Super-permission ──────────────────────────────────────────────────────
    # Implies all others; checked explicitly by the permission engine.
    ADMINISTRATOR = 1 << 62

    @classmethod
    def all(cls) -> Permission:
        result = cls.NONE
        for member in cls:
            if member not in (cls.NONE,):
                result |= member
        return result


def permission_names(perms: Permission) -> list[str]:
    """List the individual permission bit names contained in ``perms`` (for API responses)."""
    return [
        member.name
        for member in Permission
        if member.name is not None and member is not Permission.NONE and member in perms
    ]


def permissions_from_names(names: list[str]) -> Permission:
    """Build a Permission bitmask from a list of permission names. Raises on unknown names."""
    result = Permission.NONE
    for name in names:
        try:
            result |= Permission[name]
        except KeyError as exc:
            raise ValueError(f"Unknown permission: {name}") from exc
    return result


# Read-only capabilities, used when a folder or grant is marked read-only.
READ_ONLY_PERMISSIONS = Permission.VIEW | Permission.DOWNLOAD | Permission.COMMENT


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    BLOCKED = "blocked"


class DeviceStatus(StrEnum):
    """Authorization state of a device (a browser/PC) attempting to reach the server."""

    PENDING = "pending"  # awaiting admin approval — cannot sign in
    APPROVED = "approved"
    BLOCKED = "blocked"


class BackupFrequency(StrEnum):
    HOURLY = "hourly"
    DAILY = "daily"
    WEEKLY = "weekly"


class LogCategory(StrEnum):
    AUTH = "auth"
    PERMISSION = "permission"
    FILE = "file"
    SERVER = "server"
    SECURITY = "security"


class LogStatus(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    ERROR = "error"
