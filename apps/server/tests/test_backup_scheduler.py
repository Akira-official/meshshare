"""Backup-scheduler tests.

The scheduler is driven with an explicit ``now`` so time is fully controlled — no sleeping,
no flakiness.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.database import SessionLocal
from app.models.enums import BackupFrequency
from app.models.schedule import BackupSchedule
from app.services import backup_scheduler


@pytest.fixture(autouse=True)
def _ensure_schema(_app):
    """Guarantee the database schema exists for the tests that use SessionLocal directly."""
    return _app


def _make(freq, **kw) -> BackupSchedule:
    s = BackupSchedule(id=1, enabled=True, frequency=freq)
    s.hour = kw.get("hour", 2)
    s.minute = kw.get("minute", 0)
    s.day_of_week = kw.get("day_of_week", 0)
    return s


def test_compute_next_run_hourly():
    now = datetime(2026, 7, 5, 10, 30, 0)
    nxt = backup_scheduler.compute_next_run(now, _make(BackupFrequency.HOURLY, minute=15))
    assert nxt == datetime(2026, 7, 5, 11, 15, 0)


def test_compute_next_run_daily_rolls_to_tomorrow():
    now = datetime(2026, 7, 5, 10, 30, 0)  # past 02:00 already
    nxt = backup_scheduler.compute_next_run(now, _make(BackupFrequency.DAILY, hour=2, minute=0))
    assert nxt == datetime(2026, 7, 6, 2, 0, 0)


def test_compute_next_run_weekly():
    now = datetime(2026, 7, 5, 10, 30, 0)  # 2026-07-05 is a Sunday (weekday 6)
    # Next Monday (weekday 0) at 03:00.
    nxt = backup_scheduler.compute_next_run(
        now, _make(BackupFrequency.WEEKLY, day_of_week=0, hour=3)
    )
    assert nxt.weekday() == 0 and nxt.hour == 3 and nxt > now


def test_disabled_schedule_never_runs():
    with SessionLocal() as db:
        backup_scheduler.update_schedule(db, enabled=False)
        assert backup_scheduler.run_due_backups(db, datetime.now()) is None


def test_due_backup_runs_and_reschedules():
    with SessionLocal() as db:
        base = datetime(2026, 7, 5, 1, 0, 0)
        backup_scheduler.update_schedule(
            db,
            now=base,
            enabled=True,
            frequency=BackupFrequency.DAILY,
            hour=2,
            minute=0,
            retention_count=0,
        )
        schedule = backup_scheduler.get_or_create_schedule(db)
        assert schedule.next_run_at == datetime(2026, 7, 5, 2, 0, 0)

        # Not due yet.
        assert backup_scheduler.run_due_backups(db, datetime(2026, 7, 5, 1, 59, 0)) is None

        # Due -> creates a backup and reschedules to the next day.
        info = backup_scheduler.run_due_backups(db, datetime(2026, 7, 5, 2, 0, 30))
        assert info is not None and "scheduled" in info.name
        schedule = backup_scheduler.get_or_create_schedule(db)
        assert schedule.last_status == "success"
        assert schedule.next_run_at == datetime(2026, 7, 6, 2, 0, 0)


def test_retention_prunes_old_scheduled_backups():
    with SessionLocal() as db:
        backup_scheduler.update_schedule(
            db, enabled=True, frequency=BackupFrequency.HOURLY, minute=0, retention_count=2
        )
        # Fire several scheduled backups an hour apart; only the newest 2 should remain.
        start = datetime(2026, 8, 1, 0, 30, 0)
        for i in range(4):
            schedule = backup_scheduler.get_or_create_schedule(db)
            schedule.next_run_at = start + timedelta(hours=i)
            db.commit()
            backup_scheduler.run_due_backups(db, start + timedelta(hours=i, minutes=1))

    from app.core.paths import get_data_paths

    scheduled = list(get_data_paths().backups_dir.glob("meshshare-backup-*-scheduled.zip"))
    assert len(scheduled) <= 2, f"retention should cap scheduled backups, found {len(scheduled)}"


def test_schedule_endpoints(admin_client):
    assert admin_client.get("/api/backups/schedule").status_code == 200

    r = admin_client.put(
        "/api/backups/schedule",
        json={"enabled": True, "frequency": "daily", "hour": 3, "minute": 30, "retention_count": 5},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] and body["frequency"] == "daily" and body["hour"] == 3
    assert body["next_run_at"] is not None

    # Disabling clears the next run.
    off = admin_client.put("/api/backups/schedule", json={"enabled": False}).json()
    assert off["enabled"] is False and off["next_run_at"] is None
