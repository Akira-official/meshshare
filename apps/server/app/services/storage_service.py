"""Storage-location management: choose which disk/folder holds file blobs, and migrate to it.

Keeps the small stuff (database, logs, config) in the Mesh Share data directory while letting the
large user files live on a roomier disk. Changing the location physically moves the existing
blobs to the new place, then the app keeps reading/writing there.

Config changes are restricted to the server PC (loopback) at the API layer, like the mirror drive.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy.orm import Session as OrmSession

from app.core.logging import get_logger
from app.core.paths import get_data_paths
from app.core.time import utcnow
from app.models.storage_config import STORAGE_ID, StorageConfig
from app.services import storage

logger = get_logger(__name__)


class StorageError(Exception):
    """Raised for an invalid storage target or a failed migration."""


def get_or_create_config(db: OrmSession) -> StorageConfig:
    config = db.get(StorageConfig, STORAGE_ID)
    if config is None:
        config = StorageConfig(id=STORAGE_ID)
        db.add(config)
        db.flush()
    return config


def refresh_state(db: OrmSession) -> None:
    """Apply the persisted storage location to the running process (called on startup/change)."""
    config = get_or_create_config(db)
    storage.set_custom_base(config.custom_path or None)


def default_root() -> Path:
    """The built-in storage location (inside the data directory)."""
    return get_data_paths().storage_dir.parent


def validate_target(path_str: str) -> Path:
    """Validate a candidate storage base: absolute, creatable and writable."""
    if not path_str or not path_str.strip():
        raise StorageError("Storage path is required")
    path = Path(path_str.strip()).expanduser()
    if not path.is_absolute():
        raise StorageError("Storage path must be absolute (e.g. D:\\MeshShareData)")
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise StorageError(f"Invalid storage path: {exc}") from exc
    try:
        resolved.mkdir(parents=True, exist_ok=True)
        probe = resolved / ".meshshare_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise StorageError(f"Storage path is not writable: {exc}") from exc
    return resolved


def _files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def _same_disk(a: Path, b: Path) -> bool:
    return a.stat().st_dev == b.stat().st_dev


def _copy_tree(src: Path, dst: Path, created: list[Path]) -> int:
    """Copy files missing from ``dst``, noting each one created so a failure can be undone."""
    copied = 0
    for file in _files(src):
        target = dst / file.relative_to(src)
        if target.exists() and target.stat().st_size == file.stat().st_size:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        created.append(target)
        shutil.copy2(file, target)
        copied += 1
    return copied


def relocate(db: OrmSession, target_path: str | None) -> tuple[StorageConfig, int]:
    """Point storage at ``target_path`` (None/empty = default) and migrate existing blobs there.

    Returns ``(config, files_moved)``. Raises :class:`StorageError` on a bad target.
    """
    config = get_or_create_config(db)

    if target_path and target_path.strip():
        new_base = validate_target(target_path)
        # Disallow nesting inside the current storage to avoid moving a tree into itself.
        current = storage.storage_root("storage").resolve()
        if new_base == current.parent or current == new_base or current in new_base.parents:
            raise StorageError("Choose a different folder from the current storage location")
        new_custom: str | None = str(new_base)
    else:
        new_base = default_root()
        new_custom = None

    old_storage = storage.storage_root("storage")
    old_versions = storage.storage_root("versions")

    if str(new_base) == str(config.custom_path or default_root()):
        return config, 0  # already here — nothing to move

    trees = [(old_storage, new_base / "storage"), (old_versions, new_base / "versions")]
    for _src, dst in trees:
        dst.mkdir(parents=True, exist_ok=True)

    moved = 0
    if not _same_disk(old_storage, new_base):
        # Across disks: copy everything first and only then switch over. Files stay available
        # throughout, and running out of space or unplugging the drive changes nothing.
        needed = sum(f.stat().st_size for src, _dst in trees for f in _files(src))
        free = shutil.disk_usage(new_base).free
        if needed > free:
            raise StorageError(
                f"Not enough space there: {needed / 1024**3:.1f} GB needed, "
                f"{free / 1024**3:.1f} GB free"
            )
        created: list[Path] = []
        try:
            for src, dst in trees:
                moved += _copy_tree(src, dst, created)
        except OSError as exc:
            for path in created:
                path.unlink(missing_ok=True)
            raise StorageError(f"Copying to the new location failed: {exc}") from exc

    config.custom_path = new_custom or ""
    config.last_moved_at = utcnow()
    db.commit()
    storage.set_custom_base(new_custom)

    # Same disk: instant renames. Different disk: remove the originals (now duplicates), plus
    # carry over anything uploaded while the copy was running.
    for src, dst in trees:
        for file in _files(src):
            target = dst / file.relative_to(src)
            if target.exists() and target.stat().st_size == file.stat().st_size:
                file.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(file), str(target))
                moved += 1
    logger.info("Storage relocated to %s (%d files moved)", new_base, moved)
    return config, moved
