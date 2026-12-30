"""Schemas for drives shared in place."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.files import FolderOut


class DiskOut(BaseModel):
    path: str
    label: str
    total_bytes: int | None
    free_bytes: int | None
    is_shared: bool


class ShareDriveRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    name: str = Field(min_length=1, max_length=255)
    # Start closed to everyone but owners, so people can be added before anyone sees it.
    restricted: bool = False


class DriveFolderOut(BaseModel):
    name: str
    path: str
    modified_at: datetime


class DriveFileOut(DriveFolderOut):
    size_bytes: int
    mime_type: str
    extension: str


class DriveContents(BaseModel):
    drive: FolderOut
    path: str
    folders: list[DriveFolderOut]
    files: list[DriveFileOut]
    truncated: bool
