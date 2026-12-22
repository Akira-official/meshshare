"""Automatic backup schedule (a single-row configuration table).

Times are interpreted in the **server's local time** (the admin PC), so "daily at 02:00"
means 2 AM where the server lives. ``last_run_at`` / ``next_run_at`` are stored as naive local
datetimes for the same reason.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.columns import enum_column
from app.models.enums import BackupFrequency
from app.models.mixins import TimestampMixin

# The schedule is a singleton row.
SCHEDULE_ID = 1


class BackupSchedule(Base, TimestampMixin):
    __tablename__ = "backup_schedule"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=SCHEDULE_ID)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    frequency: Mapped[BackupFrequency] = mapped_column(
        enum_column(BackupFrequency, length=16), default=BackupFrequency.DAILY, nullable=False
    )
    hour: Mapped[int] = mapped_column(Integer, default=2, nullable=False)  # 0–23
    minute: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0–59
    day_of_week: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # Mon=0 (weekly)

    # Keep the newest N scheduled backups; older ones are auto-pruned. 0 = keep all.
    retention_count: Mapped[int] = mapped_column(Integer, default=7, nullable=False)

    last_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(nullable=True)
    last_status: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
