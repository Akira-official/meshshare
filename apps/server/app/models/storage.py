"""Folder, File, FileVersion and folder-level permission models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import Permission
from app.models.mixins import TimestampMixin


class Folder(Base, TimestampMixin):
    __tablename__ = "folders"
    __table_args__ = (
        # No two sibling folders may share a name (case-sensitive; enforced app-side too).
        UniqueConstraint("parent_id", "name", name="uq_folder_sibling_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), nullable=True, index=True
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Materialized path ("/1/4/9/") for fast subtree queries and breadcrumb rendering.
    materialized_path: Mapped[str] = mapped_column(
        String(1024), default="/", nullable=False, index=True
    )

    # Folder policy (spec: "Every folder should define ...").
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_read_only: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Only the roles/people in ``permissions`` (and administrators) may enter.
    is_restricted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", nullable=False
    )
    # Comma-separated allowed extensions (empty = all allowed), e.g. "pdf,docx,png".
    allowed_extensions: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    upload_limit_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_quota_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Set on a drive shared in place: the real folder on the server PC. Such a row has no child
    # rows; see ``drive_service``.
    external_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # While trashed, ``name`` holds a unique placeholder so the real name can be reused.
    original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    parent: Mapped[Folder | None] = relationship(remote_side="Folder.id", backref="children")
    files: Mapped[list[File]] = relationship(back_populates="folder", cascade="all, delete-orphan")
    permissions: Mapped[list[FolderPermission]] = relationship(
        back_populates="folder", cascade="all, delete-orphan"
    )


class File(Base, TimestampMixin):
    __tablename__ = "files"
    __table_args__ = (UniqueConstraint("folder_id", "name", name="uq_file_sibling_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    folder_id: Mapped[int] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Physical location relative to the storage root, and content metadata.
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    mime_type: Mapped[str] = mapped_column(
        String(255), default="application/octet-stream", nullable=False
    )
    extension: Mapped[str] = mapped_column(String(32), default="", nullable=False, index=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)

    current_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # While trashed, ``name`` holds a unique placeholder so the real name can be reused.
    original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    folder: Mapped[Folder] = relationship(back_populates="files")
    versions: Mapped[list[FileVersion]] = relationship(
        back_populates="file", cascade="all, delete-orphan", order_by="FileVersion.version_number"
    )


class FileVersion(Base, TimestampMixin):
    """An immutable prior state of a file. Every modification creates a new version."""

    __tablename__ = "file_versions"
    __table_args__ = (UniqueConstraint("file_id", "version_number", name="uq_file_version_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)

    file: Mapped[File] = relationship(back_populates="versions")


class FolderPermission(Base, TimestampMixin):
    """A per-folder grant to a role or a specific user, overriding global role permissions.

    Exactly one of ``role_id`` / ``user_id`` is set. This is how a folder restricts itself to
    certain roles, marks itself read-only or hidden for a group, etc. (folder-level RBAC).
    """

    __tablename__ = "folder_permissions"
    __table_args__ = (UniqueConstraint("folder_id", "role_id", "user_id", name="uq_folder_grant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    folder_id: Mapped[int] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[int | None] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=True
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )

    permissions_bits: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    read_only: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    folder: Mapped[Folder] = relationship(back_populates="permissions")

    @property
    def permissions(self) -> Permission:
        return Permission(self.permissions_bits)

    @permissions.setter
    def permissions(self, value: Permission) -> None:
        self.permissions_bits = int(value)
