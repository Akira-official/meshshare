"""Resumable uploads.

A large file is sent as a series of chunks appended to one staged file. If Wi-Fi drops, the
server's address changes, the laptop sleeps or the server restarts, the client asks how many
bytes arrived and carries on from there — nothing already sent is sent twice.

State lives on disk (``<id>.part`` + ``<id>.json``), so it survives a restart. The staged file's
own length *is* the progress, which keeps the two from ever disagreeing.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from pathlib import Path

from app.core.logging import get_logger
from app.services import storage

logger = get_logger(__name__)

CHUNK_BYTES = 64 * 1024 * 1024
_ABANDONED_AFTER = 7 * 24 * 60 * 60
_ID = re.compile(r"^[0-9a-f]{32}$")


class UploadNotFoundError(Exception):
    """No such upload session (never existed, finished, cancelled or expired)."""


class OffsetMismatchError(Exception):
    """The client is out of step; ``received`` is where it must continue from."""

    def __init__(self, received: int) -> None:
        super().__init__(received)
        self.received = received


@dataclass(frozen=True)
class UploadSession:
    id: str
    user_id: int
    folder_id: int
    filename: str
    size: int
    fingerprint: str


# Running checksum per upload: (hash, bytes hashed). Rebuilt from disk if the server restarted.
_hashers: dict[str, tuple[hashlib._Hash, int]] = {}
# The chunk currently being received for each upload, so a reconnecting client can take over
# from a dead connection that TCP has not noticed yet.
_active: dict[str, asyncio.Task[int]] = {}


def _part(upload_id: str) -> Path:
    return storage.staging_dir() / f"{upload_id}.part"


def _meta(upload_id: str) -> Path:
    return storage.staging_dir() / f"{upload_id}.json"


def received(upload_id: str) -> int:
    try:
        return _part(upload_id).stat().st_size
    except FileNotFoundError:
        raise UploadNotFoundError from None


def get(upload_id: str, *, user_id: int) -> UploadSession:
    """Load a session, treating someone else's upload as non-existent."""
    if not _ID.match(upload_id):
        raise UploadNotFoundError
    try:
        session = UploadSession(**json.loads(_meta(upload_id).read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        raise UploadNotFoundError from None
    if session.user_id != user_id:
        raise UploadNotFoundError
    return session


def start(
    *, user_id: int, folder_id: int, filename: str, size: int, fingerprint: str
) -> UploadSession:
    """Begin an upload, or pick up an unfinished one of the very same file."""
    for meta in storage.staging_dir().glob("*.json"):
        try:
            session = get(meta.stem, user_id=user_id)
            have = received(session.id)
        except UploadNotFoundError:
            continue
        if (session.folder_id, session.filename, session.size, session.fingerprint) == (
            folder_id,
            filename,
            size,
            fingerprint,
        ) and session.id not in _active:
            storage.ensure_space(size - have)
            return session

    storage.ensure_space(size)
    session = UploadSession(uuid.uuid4().hex, user_id, folder_id, filename, size, fingerprint)
    _part(session.id).touch()
    _meta(session.id).write_text(json.dumps(asdict(session)), encoding="utf-8")
    _hashers[session.id] = (hashlib.sha256(), 0)
    return session


async def _supersede(upload_id: str) -> None:
    """Stop a previous connection for this upload and wait until it has let go of the file."""
    previous = _active.get(upload_id)
    if previous is not None:
        previous.cancel()
        await asyncio.wait({previous})


async def append(session: UploadSession, offset: int, chunks: AsyncIterator[bytes]) -> int:
    """Append one chunk at ``offset``; returns the total received so far.

    Raises ``asyncio.CancelledError`` if a newer connection for the same upload takes over.
    """
    await _supersede(session.id)
    have = received(session.id)
    if offset != have:
        raise OffsetMismatchError(have)

    hasher, hashed = _hashers.get(session.id, (hashlib.sha256(), 0))
    in_step = hashed == have

    async def pump() -> int:
        with _part(session.id).open("ab", buffering=0) as out:
            sink = hasher if in_step else hashlib.sha256()
            return await storage.write_chunks(chunks, out, sink, max_bytes=session.size - have)

    task = asyncio.ensure_future(pump())
    _active[session.id] = task
    try:
        await task
    finally:
        if _active.get(session.id) is task:
            del _active[session.id]
        if in_step and _part(session.id).exists():
            # write_chunks hashes exactly what it writes, so the two stay in step even when the
            # connection died part-way through.
            _hashers[session.id] = (hasher, received(session.id))
    return received(session.id)


def _hash_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


async def finish(session: UploadSession) -> storage.StoredBlob:
    """Turn a complete upload into a stored blob."""
    await _supersede(session.id)
    have = received(session.id)
    if have != session.size:
        raise OffsetMismatchError(have)
    part = _part(session.id)
    hasher, hashed = _hashers.pop(session.id, (hashlib.sha256(), -1))
    digest = hasher.hexdigest() if hashed == have else await asyncio.to_thread(_hash_file, part)
    key = await asyncio.to_thread(storage.commit_staged, part)
    _meta(session.id).unlink(missing_ok=True)
    return storage.StoredBlob(storage_key=key, size_bytes=have, checksum_sha256=digest)


async def cancel(session: UploadSession) -> None:
    await _supersede(session.id)
    _hashers.pop(session.id, None)
    _part(session.id).unlink(missing_ok=True)
    _meta(session.id).unlink(missing_ok=True)


def sweep_abandoned() -> int:
    """Remove leftovers nobody came back for. Run at startup, when nothing is in flight."""
    now = time.time()
    removed = 0
    for path in storage.staging_dir().iterdir():
        resumable = path.suffix in {".part", ".json"} and _ID.match(path.stem)
        orphan = path.name.startswith("upload-") and path.is_file()
        if not (resumable or orphan):
            continue
        try:
            # A plain (non-resumable) upload cannot outlive the process that was receiving it.
            if orphan or now - path.stat().st_mtime > _ABANDONED_AFTER:
                path.unlink()
                removed += 1
        except OSError:
            logger.warning("Could not remove stale upload %s", path.name)
    return removed
