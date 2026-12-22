"""ORM models. Importing this package registers every model on ``Base.metadata`` so that
Alembic autogeneration and ``create_all`` see the full schema."""

from app.models.device import Device
from app.models.enums import (
    BackupFrequency,
    DeviceStatus,
    LogCategory,
    LogStatus,
    Permission,
    UserStatus,
)
from app.models.log import AuditLog
from app.models.mirror import MirrorConfig
from app.models.schedule import BackupSchedule
from app.models.share import ShareLink
from app.models.storage import File, FileVersion, Folder, FolderPermission
from app.models.storage_config import StorageConfig
from app.models.user import Role, Session, User, user_roles

__all__ = [
    "AuditLog",
    "BackupFrequency",
    "BackupSchedule",
    "Device",
    "DeviceStatus",
    "File",
    "FileVersion",
    "Folder",
    "FolderPermission",
    "MirrorConfig",
    "ShareLink",
    "StorageConfig",
    "LogCategory",
    "LogStatus",
    "Permission",
    "Role",
    "Session",
    "User",
    "UserStatus",
    "user_roles",
]
