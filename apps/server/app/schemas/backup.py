"""Schemas for backup & restore."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import BackupFrequency
from app.models.schedule import BackupSchedule
from app.services.backup_service import BackupInfo


class BackupOut(BaseModel):
    name: str
    created_at: str
    created_by: str | None
    app_version: str
    size_bytes: int
    file_count: int

    @classmethod
    def from_info(cls, info: BackupInfo) -> BackupOut:
        return cls(
            name=info.name,
            created_at=info.created_at,
            created_by=info.created_by,
            app_version=info.app_version,
            size_bytes=info.size_bytes,
            file_count=info.file_count,
        )


class CreateBackupRequest(BaseModel):
    label: str = ""


class BackupScheduleOut(BaseModel):
    enabled: bool
    frequency: str
    hour: int
    minute: int
    day_of_week: int
    retention_count: int
    last_run_at: datetime | None
    next_run_at: datetime | None
    last_status: str
    last_error: str | None

    @classmethod
    def from_schedule(cls, s: BackupSchedule) -> BackupScheduleOut:
        return cls(
            enabled=s.enabled,
            frequency=s.frequency.value,
            hour=s.hour,
            minute=s.minute,
            day_of_week=s.day_of_week,
            retention_count=s.retention_count,
            last_run_at=s.last_run_at,
            next_run_at=s.next_run_at,
            last_status=s.last_status,
            last_error=s.last_error,
        )


class BackupScheduleUpdate(BaseModel):
    enabled: bool | None = None
    frequency: BackupFrequency | None = None
    hour: int | None = Field(default=None, ge=0, le=23)
    minute: int | None = Field(default=None, ge=0, le=59)
    day_of_week: int | None = Field(default=None, ge=0, le=6)
    retention_count: int | None = Field(default=None, ge=0, le=365)
