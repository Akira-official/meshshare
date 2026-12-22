"""Schemas for the storage-location setting."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.storage_config import StorageConfig
from app.services import storage


class StorageConfigOut(BaseModel):
    custom_path: str
    effective_path: str
    is_custom: bool
    last_moved_at: datetime | None

    @classmethod
    def from_config(cls, c: StorageConfig) -> StorageConfigOut:
        return cls(
            custom_path=c.custom_path,
            effective_path=str(storage.storage_root("storage").parent),
            is_custom=bool(c.custom_path),
            last_moved_at=c.last_moved_at,
        )


class StorageRelocateRequest(BaseModel):
    # Empty string resets storage to the default location inside the data directory.
    target_path: str = Field(default="", max_length=1024)


class StorageRelocateResult(BaseModel):
    custom_path: str
    effective_path: str
    is_custom: bool
    last_moved_at: datetime | None
    files_moved: int


class UploadLimit(BaseModel):
    """Largest single file anyone may upload."""

    max_upload_bytes: int = Field(ge=1024**2, le=100 * 1024**4)
