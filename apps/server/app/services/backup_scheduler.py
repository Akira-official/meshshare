"""Automatic backup scheduler.

Two layers, kept apart so the logic is deterministically testable:

* **Pure schedule math** (`compute_next_run`) and the **due-check** (`run_due_backups`) operate
  on an explicit ``now`` — no wall-clock, no sleeping — so tests can drive time forward exactly.
* A thin **background thread** (`BackupScheduler`) just wakes every ~30s and calls
  ``run_due_backups(now=datetime.now())``. It never blocks the web server (backups run on the
  thread) and never overlaps (one due-check at a time, guarded by the schedule's ``next_run_at``).

Times are the server's local time. Missed runs (server was off) are not back-filled; the next
run is simply computed forward from the moment the check happens.
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta

from sqlalchemy.orm import Session as OrmSession

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.core.paths import get_data_paths
from app.models.enums import BackupFrequency
from app.models.schedule import SCHEDULE_ID, BackupSchedule
from app.services import backup_service
from app.services.backup_service import BackupInfo

logger = get_logger(__name__)

_SCHEDULED_LABEL = "scheduled"
_SCHEDULED_GLOB = f"meshshare-backup-*-{_SCHEDULED_LABEL}.zip"


def get_or_create_schedule(db: OrmSession) -> BackupSchedule:
    schedule = db.get(BackupSchedule, SCHEDULE_ID)
    if schedule is None:
        schedule = BackupSchedule(id=SCHEDULE_ID)
        db.add(schedule)
        db.flush()
    return schedule


def compute_next_run(now: datetime, schedule: BackupSchedule) -> datetime:
    """The next fire time strictly after ``now`` for this schedule (local, naive)."""
    minute = max(0, min(59, schedule.minute))
    hour = max(0, min(23, schedule.hour))

    if schedule.frequency == BackupFrequency.HOURLY:
        candidate = now.replace(minute=minute, second=0, microsecond=0)
        while candidate <= now:
            candidate += timedelta(hours=1)
        return candidate

    if schedule.frequency == BackupFrequency.DAILY:
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        while candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    # Weekly.
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    days_ahead = (schedule.day_of_week - candidate.weekday()) % 7
    candidate += timedelta(days=days_ahead)
    while candidate <= now:
        candidate += timedelta(days=7)
    return candidate


def update_schedule(
    db: OrmSession, *, now: datetime | None = None, **fields: object
) -> BackupSchedule:
    now = now or datetime.now()
    schedule = get_or_create_schedule(db)
    for key, value in fields.items():
        if value is not None and hasattr(schedule, key):
            setattr(schedule, key, value)
    schedule.next_run_at = compute_next_run(now, schedule) if schedule.enabled else None
    db.commit()
    return schedule


def prune_scheduled(retention_count: int) -> int:
    """Keep the newest ``retention_count`` scheduled backups; delete older ones. 0 = keep all."""
    if retention_count <= 0:
        return 0
    # Filenames embed a sortable timestamp, so lexical sort == chronological.
    archives = sorted(get_data_paths().backups_dir.glob(_SCHEDULED_GLOB), reverse=True)
    removed = 0
    for stale in archives[retention_count:]:
        try:
            stale.unlink()
            removed += 1
        except OSError:
            logger.warning("Could not prune old backup: %s", stale.name)
    return removed


def run_due_backups(db: OrmSession, now: datetime | None = None) -> BackupInfo | None:
    """Run a scheduled backup if one is due. Returns the created backup, or None."""
    now = now or datetime.now()
    schedule = get_or_create_schedule(db)

    if not schedule.enabled:
        return None
    if schedule.next_run_at is None:
        schedule.next_run_at = compute_next_run(now, schedule)
        db.commit()
        return None
    if now < schedule.next_run_at:
        return None

    info: BackupInfo | None = None
    try:
        info = backup_service.create_backup("scheduler", label=_SCHEDULED_LABEL)
        schedule.last_status = "success"
        schedule.last_error = None
        logger.info("Scheduled backup created: %s", info.name)
    except Exception as exc:  # noqa: BLE001 - a failed backup must not kill the scheduler
        schedule.last_status = "error"
        schedule.last_error = str(exc)[:512]
        logger.exception("Scheduled backup failed")

    schedule.last_run_at = now
    schedule.next_run_at = compute_next_run(now, schedule)
    db.commit()

    if info is not None:
        prune_scheduled(schedule.retention_count)
    return info


class BackupScheduler:
    """Daemon thread that periodically triggers due scheduled backups."""

    def __init__(self, check_interval_seconds: float = 30.0) -> None:
        self._interval = check_interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._loop, name="backup-scheduler", daemon=True)
        self._thread.start()
        logger.info("Backup scheduler started")

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                with SessionLocal() as db:
                    run_due_backups(db, datetime.now())
            except Exception:  # noqa: BLE001 - keep the loop alive no matter what
                logger.exception("Backup scheduler tick failed")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        logger.info("Backup scheduler stopped")
