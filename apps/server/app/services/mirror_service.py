"""Real-time mirroring of stored files to a separate drive on the server PC.

Design & security:

* **Write-only from the server side.** Whenever a blob is stored, its path is queued and a
  background worker copies it to ``<mirror>/storage/<same-relative-path>``. Uploads never wait
  on the mirror (no lag); a mirror failure is recorded but never breaks an upload.
* **Never exposed to the LAN.** Nothing reads the mirror back out over the API — there is no
  endpoint that serves mirror content, so it is only reachable at the admin PC's file explorer.
* **Locked-down config.** The target path must be absolute, writable, and *outside* the Mesh
  Share data directory (no recursion, no accidental exposure). Config endpoints are additionally
  restricted to loopback (the server PC) — see ``require_loopback`` in the API layer.
"""

from __future__ import annotations

import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Queue

from sqlalchemy.orm import Session as OrmSession

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.core.paths import get_data_paths
from app.core.time import utcnow
from app.models.mirror import MIRROR_ID, MirrorConfig
from app.services import storage

logger = get_logger(__name__)


class MirrorError(Exception):
    """Raised for an invalid mirror target or configuration."""


@dataclass
class _RuntimeState:
    enabled: bool = False
    target_path: str = ""


_state = _RuntimeState()
_queue: Queue[tuple[str, str]] = Queue()


# ── config ────────────────────────────────────────────────────────────────────


def get_or_create_config(db: OrmSession) -> MirrorConfig:
    config = db.get(MirrorConfig, MIRROR_ID)
    if config is None:
        config = MirrorConfig(id=MIRROR_ID)
        db.add(config)
        db.flush()
    return config


def refresh_state(db: OrmSession) -> None:
    """Reload the in-memory runtime state from the persisted config (called on startup/update)."""
    config = get_or_create_config(db)
    _state.enabled = config.enabled and bool(config.target_path)
    _state.target_path = config.target_path


def validate_target(path_str: str) -> Path:
    """Validate a candidate mirror path: absolute, outside the data dir, and writable."""
    if not path_str or not path_str.strip():
        raise MirrorError("Mirror path is required")
    path = Path(path_str.strip()).expanduser()
    if not path.is_absolute():
        raise MirrorError("Mirror path must be an absolute path (e.g. E:\\MeshShareMirror)")

    data_root = get_data_paths().root.resolve()
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise MirrorError(f"Invalid mirror path: {exc}") from exc

    if resolved == data_root or data_root in resolved.parents or resolved in data_root.parents:
        raise MirrorError("Mirror path must be outside the Mesh Share data directory")

    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".meshshare_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise MirrorError(f"Mirror path is not writable: {exc}") from exc
    return resolved


def update_config(
    db: OrmSession, *, enabled: bool | None = None, target_path: str | None = None
) -> MirrorConfig:
    config = get_or_create_config(db)
    if target_path is not None:
        target_path = target_path.strip()
        if target_path:
            validate_target(target_path)  # raises MirrorError on problems
        config.target_path = target_path
    if enabled is not None:
        if enabled and not config.target_path:
            raise MirrorError("Choose a mirror drive before enabling mirroring")
        if enabled:
            validate_target(config.target_path)
        config.enabled = enabled
    config.status = "active" if (config.enabled and config.target_path) else "idle"
    config.last_error = None
    db.commit()
    refresh_state(db)
    return config


# ── mirroring ─────────────────────────────────────────────────────────────────


def notify_stored(storage_key: str, kind: str = "storage") -> None:
    """Queue a freshly-stored blob for mirroring. Non-blocking; a no-op when disabled."""
    if _state.enabled:
        _queue.put((storage_key, kind))


def _copy_blob(storage_key: str, kind: str) -> int:
    """Copy one blob into the mirror, preserving its relative path. Returns bytes copied."""
    if not _state.target_path:
        return 0
    src = storage.blob_path(storage_key, kind=kind)  # raises FileNotFoundError if gone
    dest = Path(_state.target_path) / kind / storage_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size == src.stat().st_size:
        return 0  # already mirrored, identical size
    # Copy beside the target then swap in, so an interrupted copy never looks like a good one.
    partial = dest.with_name(f"{dest.name}.partial")
    try:
        shutil.copy2(src, partial)
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)
    return dest.stat().st_size


def _process_one(db: OrmSession, storage_key: str, kind: str) -> None:
    config = get_or_create_config(db)
    try:
        size = _copy_blob(storage_key, kind)
        if size > 0:
            config.files_mirrored += 1
            config.bytes_mirrored += size
        config.last_activity_at = utcnow()
        config.status = "active"
        config.last_error = None
    except FileNotFoundError:
        # Source blob vanished before mirroring (e.g. rolled-back upload) — nothing to do.
        return
    except OSError as exc:
        config.status = "error"
        config.last_error = str(exc)[:512]
        logger.warning("Mirror copy failed for %s: %s", storage_key, exc)
    db.commit()


def drain() -> int:
    """Process all queued mirror tasks synchronously. Returns the number processed."""
    processed = 0
    with SessionLocal() as db:
        while True:
            try:
                key, kind = _queue.get_nowait()
            except Empty:
                break
            _process_one(db, key, kind)
            processed += 1
    return processed


def full_resync(db: OrmSession) -> dict[str, int]:
    """Copy every existing blob into the mirror (seed a new mirror / recover after downtime)."""
    if not _state.enabled or not _state.target_path:
        raise MirrorError("Mirroring is not enabled")

    config = get_or_create_config(db)
    copied = 0
    failed = 0
    total_bytes = 0
    # Follow the configured storage location — it may be on a different disk than the data dir.
    for kind in ("storage", "versions"):
        root = storage.storage_root(kind)
        if not root.exists():
            continue
        for file in root.rglob("*"):
            if not file.is_file():
                continue
            rel = file.relative_to(root).as_posix()
            try:
                size = _copy_blob(rel, kind)
            except FileNotFoundError:
                continue  # deleted while we were copying
            except OSError as exc:
                failed += 1
                logger.warning("Mirror resync failed for %s: %s", rel, exc)
                continue
            if size > 0:
                copied += 1
                total_bytes += size
    config.files_mirrored += copied
    config.bytes_mirrored += total_bytes
    config.last_activity_at = utcnow()
    config.status = "error" if failed else "active"
    config.last_error = f"{failed} file(s) could not be copied to the mirror" if failed else None
    db.commit()
    return {"files_copied": copied, "bytes_copied": total_bytes}


# ── background worker ─────────────────────────────────────────────────────────


class MirrorWorker:
    """Daemon thread that drains the mirror queue so uploads never wait on disk I/O."""

    def __init__(self, poll_seconds: float = 1.0) -> None:
        self._poll = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        with SessionLocal() as db:
            refresh_state(db)
        self._thread = threading.Thread(target=self._loop, name="mirror-worker", daemon=True)
        self._thread.start()
        logger.info("Mirror worker started")

    def _loop(self) -> None:
        while not self._stop.wait(self._poll):
            try:
                if not _queue.empty():
                    drain()
            except Exception:  # noqa: BLE001 - keep the worker alive
                logger.exception("Mirror worker tick failed")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Mirror worker stopped")
