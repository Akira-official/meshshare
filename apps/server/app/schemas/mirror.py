"""Schemas for the secure mirror drive."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.mirror import MirrorConfig


class MirrorConfigOut(BaseModel):
    enabled: bool
    target_path: str
    status: str
    last_error: str | None
    last_activity_at: datetime | None
    files_mirrored: int
    bytes_mirrored: int

    @classmethod
    def from_config(cls, c: MirrorConfig) -> MirrorConfigOut:
        return cls(
            enabled=c.enabled,
            target_path=c.target_path,
            status=c.status,
            last_error=c.last_error,
            last_activity_at=c.last_activity_at,
            files_mirrored=c.files_mirrored,
            bytes_mirrored=c.bytes_mirrored,
        )


class MirrorConfigUpdate(BaseModel):
    enabled: bool | None = None
    target_path: str | None = Field(default=None, max_length=1024)


class MirrorResyncResult(BaseModel):
    files_copied: int
    bytes_copied: int
