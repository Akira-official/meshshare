"""Native file-blob storage.

Physical blobs are addressed by an internally-generated key (never by a user-supplied name),
so directory-traversal is impossible by construction: a request can only reference a blob that
already exists in the database. Logical names/paths live in the ``folders``/``files`` tables.

Blobs are sharded into 256 sub-directories by the first two hex chars of the key to keep any
single directory from growing unbounded.
"""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.core.paths import get_data_paths

_CHUNK = 4 * 1024 * 1024  # 4 MiB — fewer syscalls/awaits per file = faster large transfers
# Always leave this much free so the database and logs on the same disk keep working.
_RESERVE_BYTES = 256 * 1024 * 1024


class UploadTooLargeError(Exception):
    """The upload exceeds the size allowed for its folder."""


class StorageFullError(Exception):
    """The storage disk does not have room for the upload."""


@dataclass(frozen=True)
class StoredBlob:
    storage_key: str
    size_bytes: int
    checksum_sha256: str


# The admin can point storage at a different disk. This holds the chosen base directory (or None
# for the default under the data dir). It is refreshed from StorageConfig on startup and on change.
_custom_base: Path | None = None


def set_custom_base(path: str | None) -> None:
    """Set (or clear) the storage base directory. Called after loading/updating StorageConfig."""
    global _custom_base
    _custom_base = Path(path).resolve() if path else None


def custom_base() -> str:
    """The configured storage base, or an empty string when using the default location."""
    return str(_custom_base) if _custom_base is not None else ""


def _new_key() -> str:
    token = uuid.uuid4().hex
    return f"{token[:2]}/{token}"


def storage_root(kind: str = "storage") -> Path:
    """Effective root directory for a blob kind ("storage" | "versions").

    When a custom base is configured, blobs live under ``<base>/storage`` and
    ``<base>/versions``; otherwise they use the default folders inside the data directory.
    """
    if _custom_base is not None:
        return _custom_base / ("storage" if kind == "storage" else "versions")
    paths = get_data_paths()
    return paths.storage_dir if kind == "storage" else paths.versions_dir


def _root(kind: str) -> Path:
    return storage_root(kind)


def _abs_path(storage_key: str, *, kind: str = "storage") -> Path:
    """Resolve a storage key to an absolute path and verify it stays within the root."""
    root = _root(kind).resolve()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Resolved path escapes the storage root")
    return candidate


def staging_dir() -> Path:
    """Where in-progress uploads are written.

    Always on the same disk as the final blobs, so finishing an upload is an instant rename
    instead of a second full copy across drives.
    """
    base = _custom_base / ".uploads" if _custom_base is not None else get_data_paths().tmp_dir
    base.mkdir(parents=True, exist_ok=True)
    return base


def free_bytes() -> int:
    return shutil.disk_usage(staging_dir()).free


def ensure_space(incoming: int) -> None:
    """Refuse an upload that would fill the disk (which would also break the database)."""
    if incoming + _RESERVE_BYTES > free_bytes():
        raise StorageFullError("Not enough free space on the server's storage disk")


def commit_staged(staged: Path, *, kind: str = "storage") -> str:
    """Move a fully-written staged file into the blob store, returning its new key."""
    key = _new_key()
    dest = _abs_path(key, kind=kind)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(staged), str(dest))
    return key


def save_stream(
    source: BinaryIO, *, kind: str = "storage", max_bytes: int | None = None
) -> StoredBlob:
    """Persist a binary stream to a fresh blob, returning its key, size and checksum."""
    hasher = hashlib.sha256()
    size = 0
    staged = staging_dir() / f"upload-{uuid.uuid4().hex}"
    try:
        with staged.open("wb") as out:
            while chunk := source.read(_CHUNK):
                size += len(chunk)
                if max_bytes is not None and size > max_bytes:
                    raise UploadTooLargeError
                out.write(chunk)
                hasher.update(chunk)
        key = commit_staged(staged, kind=kind)
    finally:
        staged.unlink(missing_ok=True)
    return StoredBlob(storage_key=key, size_bytes=size, checksum_sha256=hasher.hexdigest())


async def write_chunks(
    chunks: AsyncIterator[bytes],
    out: BinaryIO,
    hasher: hashlib._Hash,
    *,
    max_bytes: int | None = None,
) -> int:
    """Pump an async byte stream into ``out``; returns the number of bytes received.

    Bytes are gathered into large blocks and written + hashed on a worker thread while the next
    block is still arriving, so disk and network overlap and a slow disk never stalls the event
    loop (and with it, every other user). ``max_bytes`` is enforced *before* anything is written.
    """

    def work(block: bytearray) -> None:
        out.write(block)
        hasher.update(block)

    received = 0
    buffer = bytearray()
    pending: asyncio.Future[None] | None = None
    try:
        async for chunk in chunks:
            received += len(chunk)
            if max_bytes is not None and received > max_bytes:
                raise UploadTooLargeError
            buffer += chunk
            if len(buffer) >= _CHUNK:
                if pending is not None:
                    await asyncio.shield(pending)
                pending = asyncio.ensure_future(asyncio.to_thread(work, buffer))
                buffer = bytearray()
        if pending is not None:
            await asyncio.shield(pending)
            pending = None
        if buffer:
            pending = asyncio.ensure_future(asyncio.to_thread(work, buffer))
            await asyncio.shield(pending)
            pending = None
    finally:
        # Never let the caller close the file while a worker thread is still writing to it.
        if pending is not None:
            await asyncio.wait({pending})
    return received


async def save_async_stream(
    chunks: AsyncIterator[bytes], *, kind: str = "storage", max_bytes: int | None = None
) -> StoredBlob:
    """Persist an async byte stream (e.g. a raw request body) to a blob in a single write."""
    hasher = hashlib.sha256()
    staged = staging_dir() / f"upload-{uuid.uuid4().hex}"
    try:
        with staged.open("wb", buffering=0) as out:
            size = await write_chunks(chunks, out, hasher, max_bytes=max_bytes)
        key = await asyncio.to_thread(commit_staged, staged, kind=kind)
    finally:
        staged.unlink(missing_ok=True)
    return StoredBlob(storage_key=key, size_bytes=size, checksum_sha256=hasher.hexdigest())


def copy_blob(storage_key: str, *, from_kind: str = "storage", to_kind: str = "storage") -> str:
    """Duplicate an existing blob to a new key (used when restoring a version)."""
    src = _abs_path(storage_key, kind=from_kind)
    new_key = _new_key()
    dest = _abs_path(new_key, kind=to_kind)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return new_key


def blob_path(storage_key: str, *, kind: str = "storage") -> Path:
    """Absolute path of an existing blob, for streaming downloads."""
    path = _abs_path(storage_key, kind=kind)
    if not path.is_file():
        raise FileNotFoundError(storage_key)
    return path


def delete_blob(storage_key: str, *, kind: str = "storage") -> None:
    try:
        _abs_path(storage_key, kind=kind).unlink(missing_ok=True)
    except ValueError:
        pass  # never let a bad key delete anything outside the root
