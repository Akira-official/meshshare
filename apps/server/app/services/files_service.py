"""Folder-tree operations: path/breadcrumb helpers, uploads with automatic versioning, and
version restore. Kept separate from the HTTP layer so the logic is unit-testable."""

from __future__ import annotations

import mimetypes
import unicodedata
from pathlib import PurePosixPath
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.models.storage import File, FileVersion, Folder
from app.models.user import User
from app.schemas.files import Breadcrumb
from app.services import storage

_MAX_NAME = 255


def materialized_path_for(parent: Folder | None) -> str:
    """Path of ancestor ids (not including self), e.g. root -> "/", child of #1 -> "/1/"."""
    if parent is None:
        return "/"
    return f"{parent.materialized_path}{parent.id}/"


def ancestor_ids(folder: Folder) -> list[int]:
    return [int(part) for part in folder.materialized_path.strip("/").split("/") if part]


def build_breadcrumbs(db: OrmSession, folder: Folder) -> list[Breadcrumb]:
    ids = ancestor_ids(folder)
    crumbs: list[Breadcrumb] = []
    if ids:
        ancestors = {f.id: f for f in db.scalars(select(Folder).where(Folder.id.in_(ids))).all()}
        crumbs = [Breadcrumb(id=i, name=ancestors[i].name) for i in ids if i in ancestors]
    crumbs.append(Breadcrumb(id=folder.id, name=folder.name))
    return crumbs


def folder_in_trash(db: OrmSession, folder: Folder) -> bool:
    """True when the folder, or any folder above it, has been moved to trash."""
    if folder.deleted_at is not None:
        return True
    ids = ancestor_ids(folder)
    if not ids:
        return False
    return (
        db.scalar(
            select(Folder.id).where(Folder.id.in_(ids), Folder.deleted_at.is_not(None)).limit(1)
        )
        is not None
    )


def is_available(db: OrmSession, file: File | None) -> bool:
    """A file can be served only while neither it nor any containing folder is trashed."""
    return file is not None and file.deleted_at is None and not folder_in_trash(db, file.folder)


def sanitize_filename(filename: str) -> str:
    """Reduce an uploaded filename to a safe leaf name (no path components, no separators)."""
    leaf = PurePosixPath(filename.replace("\\", "/")).name
    # Drop control characters, and normalise so "é"/Devanagari typed on a Mac and on Windows
    # resolve to the same file instead of two look-alikes.
    leaf = "".join(c for c in unicodedata.normalize("NFC", leaf) if ord(c) >= 32).strip()
    if len(leaf) > _MAX_NAME:
        stem, dot, ext = leaf.rpartition(".")
        leaf = f"{stem[: _MAX_NAME - len(ext) - 1]}.{ext}" if dot and len(ext) < 32 else leaf
        leaf = leaf[:_MAX_NAME]
    return leaf or "file"


def _extension(name: str) -> str:
    suffix = PurePosixPath(name).suffix.lstrip(".").lower()
    return suffix[:32]


def save_uploaded_file(
    db: OrmSession,
    user: User,
    folder: Folder,
    filename: str,
    source: BinaryIO,
    *,
    max_bytes: int | None = None,
) -> tuple[File, bool]:
    """Create a file, or overwrite an existing same-named file (creating a version).

    Returns ``(file, created)`` where ``created`` is True for a new file, False for an
    overwrite. The previous blob is retained as the prior version — no data is copied.
    """
    blob = storage.save_stream(source, max_bytes=max_bytes)
    return record_uploaded_blob(db, user, folder, filename, blob)


def record_uploaded_blob(
    db: OrmSession, user: User, folder: Folder, filename: str, blob: storage.StoredBlob
) -> tuple[File, bool]:
    """Attach an already-stored blob to the folder tree (new file or new version).

    Shared by the multipart and the raw-streaming upload endpoints so both get identical
    versioning/overwrite semantics.
    """
    name = sanitize_filename(filename)
    ext = _extension(name)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"

    existing = db.scalar(
        select(File).where(
            File.folder_id == folder.id, File.name == name, File.deleted_at.is_(None)
        )
    )

    if existing is not None and (
        existing.checksum_sha256 == blob.checksum_sha256
        and existing.size_bytes == blob.size_bytes
        and existing.checksum_sha256 is not None
    ):
        # Same bytes again (typically a retry after a dropped connection): keep what we have
        # rather than storing a duplicate and inventing a meaningless version.
        storage.delete_blob(blob.storage_key)
        return existing, False

    if existing is not None:
        # Preserve current content as a version, then point the file at the new blob.
        db.add(
            FileVersion(
                file_id=existing.id,
                version_number=existing.current_version,
                storage_key=existing.storage_key,
                size_bytes=existing.size_bytes,
                checksum_sha256=existing.checksum_sha256,
                created_by=existing.owner_id,
                comment="",
            )
        )
        existing.current_version += 1
        existing.storage_key = blob.storage_key
        existing.size_bytes = blob.size_bytes
        existing.checksum_sha256 = blob.checksum_sha256
        existing.mime_type = mime
        existing.extension = ext
        db.flush()
        return existing, False

    file = File(
        name=name,
        folder_id=folder.id,
        owner_id=user.id,
        storage_key=blob.storage_key,
        size_bytes=blob.size_bytes,
        mime_type=mime,
        extension=ext,
        checksum_sha256=blob.checksum_sha256,
        current_version=1,
    )
    db.add(file)
    db.flush()
    return file, True


def restore_version(db: OrmSession, user: User, file: File, version: FileVersion) -> File:
    """Restore a prior version as the current content, snapshotting the current first."""
    db.add(
        FileVersion(
            file_id=file.id,
            version_number=file.current_version,
            storage_key=file.storage_key,
            size_bytes=file.size_bytes,
            checksum_sha256=file.checksum_sha256,
            created_by=user.id,
            comment="Snapshot before restore",
        )
    )
    # Copy the version's blob so the version row keeps its own independent blob.
    new_key = storage.copy_blob(version.storage_key)
    file.current_version += 1
    file.storage_key = new_key
    file.size_bytes = version.size_bytes
    file.checksum_sha256 = version.checksum_sha256
    db.flush()
    return file
