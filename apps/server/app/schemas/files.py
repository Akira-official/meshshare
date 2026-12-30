"""Schemas for folders, files and versions."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.storage import File, FileVersion, Folder


class CreateFolderRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_id: int | None = None


class UpdateFolderRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    parent_id: int | None = None  # move to a different parent (or null = root)
    is_hidden: bool | None = None
    is_read_only: bool | None = None


class UpdateFileRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    folder_id: int | None = None  # move to another folder


class FolderOut(BaseModel):
    id: int
    name: str
    parent_id: int | None
    owner_id: int | None
    is_hidden: bool
    is_read_only: bool
    is_restricted: bool
    is_drive: bool  # a drive shared in place; browse it through /drives
    created_at: datetime
    updated_at: datetime
    # The requesting user's effective permissions on this folder (for UI gating).
    my_permissions: list[str] = Field(default_factory=list)

    @classmethod
    def from_folder(cls, folder: Folder, *, my_permissions: list[str] | None = None) -> FolderOut:
        return cls(
            id=folder.id,
            name=folder.name,
            parent_id=folder.parent_id,
            owner_id=folder.owner_id,
            is_hidden=folder.is_hidden,
            is_read_only=folder.is_read_only,
            is_restricted=folder.is_restricted or bool(folder.permissions),
            is_drive=folder.external_path is not None,
            created_at=folder.created_at,
            updated_at=folder.updated_at,
            my_permissions=my_permissions or [],
        )


class FileOut(BaseModel):
    id: int
    name: str
    folder_id: int
    owner_id: int | None
    size_bytes: int
    mime_type: str
    extension: str
    checksum_sha256: str | None
    current_version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_file(cls, file: File) -> FileOut:
        return cls(
            id=file.id,
            name=file.name,
            folder_id=file.folder_id,
            owner_id=file.owner_id,
            size_bytes=file.size_bytes,
            mime_type=file.mime_type,
            extension=file.extension,
            checksum_sha256=file.checksum_sha256,
            current_version=file.current_version,
            created_at=file.created_at,
            updated_at=file.updated_at,
        )


class FileVersionOut(BaseModel):
    id: int
    version_number: int
    size_bytes: int
    checksum_sha256: str | None
    created_by: int | None
    created_at: datetime
    comment: str

    @classmethod
    def from_version(cls, version: FileVersion) -> FileVersionOut:
        return cls(
            id=version.id,
            version_number=version.version_number,
            size_bytes=version.size_bytes,
            checksum_sha256=version.checksum_sha256,
            created_by=version.created_by,
            created_at=version.created_at,
            comment=version.comment,
        )


class Breadcrumb(BaseModel):
    id: int
    name: str


class FolderContents(BaseModel):
    """A directory listing: the folder itself (null at root), its path, and its children."""

    folder: FolderOut | None
    breadcrumbs: list[Breadcrumb]
    folders: list[FolderOut]
    files: list[FileOut]
    my_permissions: list[str]


class FileDetail(BaseModel):
    file: FileOut
    versions: list[FileVersionOut]


class SearchResults(BaseModel):
    query: str
    folders: list[FolderOut]
    files: list[FileOut]
    truncated: bool


class FilesOverview(BaseModel):
    recent: list[FileOut]
    file_count: int
    files_bytes: int
    disk_total: int
    disk_free: int
