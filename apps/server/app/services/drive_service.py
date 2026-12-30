"""Drives shared in place: browse and stream a real folder on the server PC, copying nothing.

A shared drive is a top-level :class:`Folder` row whose ``external_path`` points at the disk. That
gives it a name, a place in the listing and the usual "who can open it" rule. What's inside is read
from disk on every request and never enters the database.

Unlike stored blobs, paths here *do* come from the user, so every one goes through :func:`locate`:

* it must stay inside the shared folder after links and junctions are followed,
* nothing hidden, system or dot-named is served (AppData, the recycle bin, ``.ssh`` ...),
* Mesh Share's own data and file store are never served, or the drive would be a way around sign-in
  secrets and folder permissions.

Drives are view-and-download only; see ``permissions.folder_access``.
"""

from __future__ import annotations

import mimetypes
import os
import shutil
import stat
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.core.paths import get_data_paths
from app.models.mirror import MIRROR_ID, MirrorConfig
from app.models.storage import Folder
from app.services import storage

# More than this in one folder is unusable in a browser anyway, and slow to send.
MAX_ENTRIES = 10_000

_CONCEALED = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
_REMOVABLE, _FIXED, _NETWORK = 2, 3, 4  # GetDriveTypeW


class DriveError(Exception):
    """The drive can't be shared; the message is safe to show."""


class DriveOfflineError(Exception):
    """The shared drive is unplugged or unreachable right now."""


@dataclass(frozen=True)
class DiskInfo:
    path: str
    label: str
    total_bytes: int | None
    free_bytes: int | None


@dataclass(frozen=True)
class Item:
    name: str
    path: str  # relative to the drive, with forward slashes
    is_folder: bool
    size_bytes: int
    modified_at: datetime

    @property
    def extension(self) -> str:
        return Path(self.name).suffix.lstrip(".").lower()

    @property
    def mime_type(self) -> str:
        return mime_type_of(self.name)


def mime_type_of(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


# ── what must never be shared ─────────────────────────────────────────────────


def _within(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def _private_dirs(db: OrmSession) -> list[Path]:
    """Mesh Share's own folders, wherever they have been moved to."""
    dirs = [
        get_data_paths().root,
        storage.storage_root("storage"),
        storage.storage_root("versions"),
    ]
    mirror = db.get(MirrorConfig, MIRROR_ID)
    if mirror is not None and mirror.target_path:
        dirs.append(Path(mirror.target_path))
    return [d.resolve() for d in dirs]


def _windows_dirs() -> list[Path]:
    names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
    return [Path(value).resolve() for name in names if (value := os.environ.get(name))]


def _is_concealed(name: str, info: os.stat_result) -> bool:
    return name.startswith(".") or bool(getattr(info, "st_file_attributes", 0) & _CONCEALED)


# ── adding and removing ───────────────────────────────────────────────────────


def shared_drives(db: OrmSession) -> list[Folder]:
    return list(db.scalars(select(Folder).where(Folder.external_path.is_not(None))).all())


def validate(db: OrmSession, path_str: str) -> Path:
    path = Path(path_str.strip())
    if not path.is_absolute():
        raise DriveError("Enter the full path, for example D:\\ or D:\\Projects")
    try:
        resolved = path.resolve()
        if not resolved.is_dir():
            raise DriveError("That drive or folder can't be found on this PC")
        with os.scandir(resolved):
            pass
    except OSError as exc:
        raise DriveError("Windows doesn't let Mesh Share open that drive or folder") from exc

    for system in _windows_dirs():
        if _within(system, resolved):
            raise DriveError(
                "Windows is on that drive, so sharing all of it would expose private files and "
                "saved passwords. Choose a folder on it instead."
            )
        if _within(resolved, system):
            raise DriveError("That folder belongs to Windows or its programs and can't be shared")
    if any(_within(resolved, private) for private in _private_dirs(db)):
        raise DriveError("Mesh Share keeps its own files there, so it can't be shared")
    return path


def find_shared(db: OrmSession, path: Path) -> Folder | None:
    """The existing share of exactly this place, if there is one."""
    target = path.resolve()
    for drive in shared_drives(db):
        if drive.external_path and Path(drive.external_path).resolve() == target:
            return drive
    return None


def available_disks() -> list[DiskInfo]:
    """Drives on this PC to choose from. Drives that hold Windows are left out."""
    if sys.platform != "win32":
        return []
    import ctypes

    kernel32 = ctypes.windll.kernel32
    system = _windows_dirs()
    disks: list[DiskInfo] = []
    mask = kernel32.GetLogicalDrives()
    for index in range(26):
        if not mask & (1 << index):
            continue
        root = f"{chr(65 + index)}:\\"
        kind = kernel32.GetDriveTypeW(root)
        if kind == _NETWORK:
            # Asking an unreachable network drive for its size can hang for a long time.
            disks.append(DiskInfo(root, "Network drive", None, None))
            continue
        if kind not in (_REMOVABLE, _FIXED) or any(
            d.drive.upper() == root[:2].upper() for d in system
        ):
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue  # an empty card reader
        label = ctypes.create_unicode_buffer(261)
        kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        disks.append(DiskInfo(root, label.value, usage.total, usage.free))
    return disks


# ── reading ───────────────────────────────────────────────────────────────────


def _root_of(drive: Folder) -> Path:
    if drive.external_path is None:
        raise FileNotFoundError
    try:
        root = Path(drive.external_path).resolve()
        online = root.is_dir()
    except OSError as exc:
        raise DriveOfflineError from exc
    if not online:
        raise DriveOfflineError
    return root


def locate(db: OrmSession, drive: Folder, relative: str) -> Path:
    """Turn a path from a request into a real one, or raise ``FileNotFoundError``.

    Everything refused looks the same as something that doesn't exist.
    """
    root = _root_of(drive)
    parts = [p for p in relative.split("/") if p]
    # ":" would reach another drive or an NTFS alternate stream; "\\" is a second separator.
    if any(p in (".", "..") or any(c in p for c in '\\:\0<>"|?*') for p in parts):
        raise FileNotFoundError(relative)
    try:
        target = root.joinpath(*parts).resolve(strict=True)
        if not _within(target, root):
            raise FileNotFoundError(relative)
        # Check the real names, so short names like APPDAT~1 don't slip past.
        step = root
        for name in target.relative_to(root).parts:
            step = step / name
            if _is_concealed(name, step.lstat()):
                raise FileNotFoundError(relative)
    except FileNotFoundError:
        raise
    except (OSError, ValueError, RuntimeError) as exc:
        raise FileNotFoundError(relative) from exc
    if any(_within(target, private) for private in _private_dirs(db)):
        raise FileNotFoundError(relative)
    return target


def list_items(db: OrmSession, drive: Folder, relative: str) -> tuple[list[Item], bool]:
    """What's in a folder, and whether the list was cut short. May raise ``PermissionError``."""
    folder = locate(db, drive, relative)
    if not folder.is_dir():
        raise FileNotFoundError(relative)
    private = _private_dirs(db)
    prefix = "/".join(p for p in relative.split("/") if p)
    items: list[Item] = []
    with os.scandir(folder) as entries:
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
                junction = hasattr(entry, "is_junction") and entry.is_junction()
                if entry.is_symlink() or junction or _is_concealed(entry.name, info):
                    continue
                is_folder = entry.is_dir(follow_symlinks=False)
                if not is_folder and not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue  # vanished or unreadable; the rest of the folder is still useful
            if is_folder and folder / entry.name in private:
                continue
            if len(items) == MAX_ENTRIES:
                return items, True
            items.append(
                Item(
                    name=entry.name,
                    path=f"{prefix}/{entry.name}" if prefix else entry.name,
                    is_folder=is_folder,
                    size_bytes=0 if is_folder else info.st_size,
                    modified_at=datetime.fromtimestamp(info.st_mtime, UTC),
                )
            )
    return items, False
