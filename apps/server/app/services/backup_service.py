"""One-click backup and restore of the entire Mesh Share system.

A backup is a single ``.zip`` under the data directory's ``backups/`` folder containing a
consistent snapshot of everything needed to fully recover:

  manifest.json · meshshare.db · storage/** · versions/** · config.json · jwt_secret

The database is snapshotted with SQLite's online-backup API so it is consistent even while the
server is running. Restore is destructive, so it first takes an automatic safety backup, then
replaces the database (live, via the same backup API) and the file trees.

Security: archive extraction is hardened against **zip-slip** — every member's resolved path
must stay inside the target directory, or the whole restore is rejected.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app import __version__
from app.core.database import SessionLocal, engine
from app.core.logging import get_logger
from app.core.paths import get_data_paths
from app.core.time import utcnow
from app.services import storage

logger = get_logger(__name__)

_MANIFEST_NAME = "manifest.json"
_DB_ARCHIVE_NAME = "meshshare.db"
_BACKUP_PREFIX = "meshshare-backup-"
_BACKUP_SUFFIX = ".zip"


@dataclass(frozen=True)
class BackupInfo:
    name: str
    created_at: str
    created_by: str | None
    app_version: str
    size_bytes: int
    file_count: int


class BackupError(Exception):
    """Raised for invalid backup archives or unsafe contents."""


# ── helpers ─────────────────────────────────────────────────────────────────


def _sqlite_db_path() -> Path:
    return get_data_paths().database_file


def _is_sqlite() -> bool:
    return str(engine.url).startswith("sqlite")


def _snapshot_db(target: Path) -> None:
    """Consistent copy of the live SQLite DB using the online-backup API."""
    raw = engine.raw_connection()
    try:
        source: sqlite3.Connection = raw.driver_connection  # type: ignore[assignment]
        dest = sqlite3.connect(str(target))
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        raw.close()


def _safe_extract_member(zf: zipfile.ZipFile, member: zipfile.ZipInfo, base: Path) -> None:
    """Extract one member, refusing any path that escapes ``base`` (zip-slip guard)."""
    target = (base / member.filename).resolve()
    if base.resolve() != target and base.resolve() not in target.parents:
        raise BackupError(f"Unsafe path in archive: {member.filename}")
    if member.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(member) as src, target.open("wb") as out:
        shutil.copyfileobj(src, out)


def _add_tree(zf: zipfile.ZipFile, root: Path, arc_prefix: str) -> int:
    count = 0
    if not root.exists():
        return 0
    for path in root.rglob("*"):
        if path.is_file():
            try:
                zf.write(path, f"{arc_prefix}/{path.relative_to(root).as_posix()}")
            except FileNotFoundError:
                continue  # permanently deleted while the backup was running
            count += 1
    return count


def _validate_backup_name(name: str) -> Path:
    """Resolve a backup filename to a path inside backups/, rejecting traversal."""
    if (
        not name.startswith(_BACKUP_PREFIX)
        or not name.endswith(_BACKUP_SUFFIX)
        or "/" in name
        or "\\" in name
    ):
        raise BackupError("Invalid backup name")
    backups = get_data_paths().backups_dir
    path = (backups / name).resolve()
    if path.parent != backups.resolve():
        raise BackupError("Invalid backup path")
    return path


# ── public API ───────────────────────────────────────────────────────────────


def create_backup(created_by: str | None, *, label: str = "") -> BackupInfo:
    if not _is_sqlite():
        raise BackupError("Automatic backup currently supports the default SQLite database only.")

    paths = get_data_paths()
    timestamp = utcnow().strftime("%Y%m%d-%H%M%S")
    token = uuid.uuid4().hex[:6]  # ensures two backups in the same second never collide
    suffix = f"-{label}" if label else ""
    name = f"{_BACKUP_PREFIX}{timestamp}-{token}{suffix}{_BACKUP_SUFFIX}"
    archive_path = paths.backups_dir / name
    partial_path = archive_path.with_suffix(".partial")

    tmp_db = paths.tmp_dir / f"backup-db-{timestamp}-{token}.sqlite"
    paths.tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        _snapshot_db(tmp_db)
        file_count = 0
        # Media is already compressed; deflating it again would only make backups many times
        # slower. The database is worth compressing. The archive gets its real name only once
        # complete, so an interrupted backup is never mistaken for a usable one.
        with zipfile.ZipFile(partial_path, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
            zf.write(tmp_db, _DB_ARCHIVE_NAME, compress_type=zipfile.ZIP_DEFLATED)
            # Follow the configured storage location (may be on another disk).
            file_count += _add_tree(zf, storage.storage_root("storage"), "storage")
            file_count += _add_tree(zf, storage.storage_root("versions"), "versions")
            if paths.config_file.exists():
                zf.write(paths.config_file, "config.json")
            jwt_file = paths.root / ".jwt_secret"
            if jwt_file.exists():
                zf.write(jwt_file, "jwt_secret")

            manifest = {
                "app_version": __version__,
                "created_at": utcnow().isoformat(),
                "created_by": created_by,
                "file_count": file_count,
            }
            zf.writestr(_MANIFEST_NAME, json.dumps(manifest, indent=2))
        partial_path.replace(archive_path)
    finally:
        tmp_db.unlink(missing_ok=True)
        partial_path.unlink(missing_ok=True)

    logger.info("Backup created: %s (%d files)", name, file_count)
    return _read_backup_info(archive_path)


def list_backups() -> list[BackupInfo]:
    backups: list[BackupInfo] = []
    for path in sorted(
        get_data_paths().backups_dir.glob(f"{_BACKUP_PREFIX}*{_BACKUP_SUFFIX}"), reverse=True
    ):
        try:
            backups.append(_read_backup_info(path))
        except (BackupError, zipfile.BadZipFile, KeyError):
            logger.warning("Skipping unreadable backup: %s", path.name)
    return backups


def _read_backup_info(path: Path) -> BackupInfo:
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read(_MANIFEST_NAME))
    return BackupInfo(
        name=path.name,
        created_at=manifest.get("created_at", ""),
        created_by=manifest.get("created_by"),
        app_version=manifest.get("app_version", "unknown"),
        size_bytes=path.stat().st_size,
        file_count=manifest.get("file_count", 0),
    )


def backup_path(name: str) -> Path:
    path = _validate_backup_name(name)
    if not path.exists():
        raise BackupError("Backup not found")
    return path


def delete_backup(name: str) -> None:
    backup_path(name).unlink()


def import_backup(source: Path, original_name: str) -> BackupInfo:
    """Validate and store an uploaded backup archive so it can then be restored."""
    if not zipfile.is_zipfile(source):
        raise BackupError("Uploaded file is not a valid backup archive")
    with zipfile.ZipFile(source) as zf:
        names = zf.namelist()
        if _MANIFEST_NAME not in names or _DB_ARCHIVE_NAME not in names:
            raise BackupError("Archive is missing required backup contents")

    timestamp = utcnow().strftime("%Y%m%d-%H%M%S")
    name = f"{_BACKUP_PREFIX}{timestamp}-imported{_BACKUP_SUFFIX}"
    dest = get_data_paths().backups_dir / name
    shutil.move(str(source), str(dest))
    return _read_backup_info(dest)


def _reconcile_restored_database() -> None:
    """Make a restored database match the machine it was restored onto.

    It remembers where files were stored when the backup was *made*, but we just put them in the
    location configured *now*. Without this the app would look in the old place after a restart
    and every file would appear to be missing. Backups from older versions also need upgrading.
    """
    from app.db.bootstrap import init_database
    from app.services import mirror_service, storage_service

    init_database()
    with SessionLocal() as db:
        storage_service.get_or_create_config(db).custom_path = storage.custom_base()
        db.commit()
        mirror_service.refresh_state(db)


def restore_backup(name: str, *, restored_by: str | None) -> BackupInfo:
    """Restore the system from a backup. Takes a safety backup of the current state first."""
    if not _is_sqlite():
        raise BackupError("Automatic restore currently supports the default SQLite database only.")

    archive = backup_path(name)
    paths = get_data_paths()

    with zipfile.ZipFile(archive) as zf:
        members = zf.infolist()
        member_names = {m.filename for m in members}
        if _MANIFEST_NAME not in member_names or _DB_ARCHIVE_NAME not in member_names:
            raise BackupError("Archive is missing required backup contents")

    # 1) Safety backup so a bad restore is always recoverable.
    create_backup(restored_by, label="pre-restore")

    # 2) Extract into a validated staging directory (zip-slip guarded).
    staging = paths.tmp_dir / f"restore-{utcnow().strftime('%Y%m%d-%H%M%S')}"
    staging.mkdir(parents=True, exist_ok=True)
    set_aside: list[tuple[Path, Path]] = []
    try:
        with zipfile.ZipFile(archive) as zf:
            for member in zf.infolist():
                _safe_extract_member(zf, member, staging)

        # 3) Swap in the file trees at the *current* storage location (any disk). The old trees
        #    are set aside, not deleted, until the whole restore has succeeded.
        for subdir in ("storage", "versions"):
            live = storage.storage_root(subdir)
            if live.exists():
                aside = live.with_name(f"{live.name}.before-restore-{uuid.uuid4().hex[:6]}")
                live.rename(aside)
                set_aside.append((aside, live))
            live.mkdir(parents=True, exist_ok=True)
            incoming = staging / subdir
            if incoming.exists():
                for item in incoming.rglob("*"):
                    if item.is_file():
                        target = live / item.relative_to(incoming)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(item), str(target))

        # 4) Restore the database live via the online-backup API, then reset the pool.
        source = sqlite3.connect(str(staging / _DB_ARCHIVE_NAME))
        raw = engine.raw_connection()
        try:
            dest: sqlite3.Connection = raw.driver_connection  # type: ignore[assignment]
            source.backup(dest)
            raw.commit()
        finally:
            raw.close()
            source.close()
        engine.dispose()
        _reconcile_restored_database()

        # 5) Restore config / jwt secret if present.
        if (staging / "config.json").exists():
            shutil.copy2(staging / "config.json", paths.config_file)
        if (staging / "jwt_secret").exists():
            shutil.copy2(staging / "jwt_secret", paths.root / ".jwt_secret")
    except Exception as exc:
        for aside, live in set_aside:
            shutil.rmtree(live, ignore_errors=True)
            aside.rename(live)
        if isinstance(exc, OSError):
            raise BackupError(
                f"Restore stopped and your current files were kept: {exc}. "
                "If someone is downloading a file, try again when they finish."
            ) from exc
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    for aside, _live in set_aside:
        shutil.rmtree(aside, ignore_errors=True)

    logger.warning("System restored from backup: %s", name)
    return _read_backup_info(archive)
