"""Trash: move items out of the way, bring them back, or remove them for good.

A trashed row keeps its place in the tree but swaps its name for a unique placeholder. The
database only allows one row per name in a folder, so without this, uploading ``intro.mp4``
after deleting an old ``intro.mp4`` would fail.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.time import utcnow
from app.models.storage import File, Folder
from app.services import storage
from app.services.files_service import ancestor_ids

Item = File | Folder


@dataclass(frozen=True)
class PurgeResult:
    storage_keys: list[str]
    files: int
    bytes_freed: int


def _placeholder(item: Item) -> str:
    return f".trash-{item.id}"


def move_to_trash(item: Item) -> None:
    item.deleted_at = utcnow()
    item.original_name = item.name
    item.name = _placeholder(item)


def release_legacy_names(db: OrmSession) -> None:
    """Upgrade items trashed by older versions, which left their real name blocking reuse."""
    rows: list[Item] = [
        *db.scalars(select(File).where(File.deleted_at.is_not(None), File.original_name.is_(None))),
        *db.scalars(
            select(Folder).where(Folder.deleted_at.is_not(None), Folder.original_name.is_(None))
        ),
    ]
    for row in rows:
        row.original_name = row.name
        row.name = _placeholder(row)
    db.flush()


def list_trash(db: OrmSession) -> tuple[list[Folder], list[File]]:
    """Top-level trashed items, newest first. Contents of a trashed folder are implied by it."""
    folders = db.scalars(
        select(Folder).where(Folder.deleted_at.is_not(None)).order_by(Folder.deleted_at.desc())
    ).all()
    trashed_ids = {f.id for f in folders}
    files = db.scalars(
        select(File).where(File.deleted_at.is_not(None)).order_by(File.deleted_at.desc())
    ).all()

    def covered(folder: Folder) -> bool:
        return any(i in trashed_ids for i in ancestor_ids(folder))

    return (
        [f for f in folders if not covered(f)],
        [f for f in files if f.folder_id not in trashed_ids and not covered(f.folder)],
    )


def _free_name(taken: set[str], name: str, *, is_file: bool) -> str:
    if name not in taken:
        return name
    path = PurePosixPath(name)
    stem, suffix = (path.stem, path.suffix) if is_file else (name, "")
    n = 1
    while True:
        tag = " (restored)" if n == 1 else f" (restored {n})"
        candidate = f"{stem[: 255 - len(tag) - len(suffix)]}{tag}{suffix}"
        if candidate not in taken:
            return candidate
        n += 1


def restore(db: OrmSession, item: Item) -> None:
    """Put an item back where it was, renaming it only if the name has since been reused."""
    if isinstance(item, File):
        names = db.scalars(select(File.name).where(File.folder_id == item.folder_id)).all()
    else:
        names = db.scalars(
            select(Folder.name).where(
                Folder.parent_id.is_(None)
                if item.parent_id is None
                else Folder.parent_id == item.parent_id
            )
        ).all()
    wanted = item.original_name or item.name
    item.name = _free_name(set(names), wanted, is_file=isinstance(item, File))
    item.original_name = None
    item.deleted_at = None
    db.flush()


def folder_files(db: OrmSession, folder: Folder) -> list[File]:
    """Every file anywhere under ``folder``."""
    prefix = f"{folder.materialized_path}{folder.id}/"
    return list(
        db.scalars(
            select(File)
            .join(Folder, Folder.id == File.folder_id)
            .where((Folder.id == folder.id) | Folder.materialized_path.startswith(prefix))
        ).all()
    )


def purge(db: OrmSession, item: Item) -> PurgeResult:
    """Delete an item's records for good.

    The caller must delete the returned blobs only *after* committing: a crash in between then
    leaves harmless orphaned bytes, never a listed file whose content is gone.
    """
    files = [item] if isinstance(item, File) else folder_files(db, item)
    keys: list[str] = []
    freed = 0
    for file in files:
        keys.append(file.storage_key)
        freed += file.size_bytes
        for version in file.versions:
            keys.append(version.storage_key)
            freed += version.size_bytes
        db.delete(file)
    db.flush()
    if isinstance(item, Folder):
        prefix = f"{item.materialized_path}{item.id}/"
        subfolders = db.scalars(
            select(Folder).where(Folder.materialized_path.startswith(prefix))
        ).all()
        # Deepest first, so no parent disappears before its children.
        for sub in sorted(subfolders, key=lambda f: len(ancestor_ids(f)), reverse=True):
            db.delete(sub)
            db.flush()
        db.delete(item)
        db.flush()
    return PurgeResult(storage_keys=keys, files=len(files), bytes_freed=freed)


def delete_blobs(keys: list[str]) -> None:
    for key in keys:
        storage.delete_blob(key)
