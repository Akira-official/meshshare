"""Schemas for share links."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.share import ShareLink
from app.services import share_service


class ShareCreate(BaseModel):
    password: str | None = Field(default=None, min_length=1, max_length=128)
    expires_in_hours: int | None = Field(default=None, ge=1, le=8760)  # up to 1 year
    max_downloads: int | None = Field(default=None, ge=1, le=1_000_000)
    allow_download: bool = True
    note: str = Field(default="", max_length=256)


class ShareOut(BaseModel):
    """Owner-facing view of a share (management screens)."""

    id: int
    token: str
    url: str
    file_id: int
    file_name: str
    has_password: bool
    allow_download: bool
    expires_at: datetime | None
    max_downloads: int | None
    download_count: int
    downloads_left: int | None
    is_expired: bool
    is_revoked: bool
    note: str
    created_at: datetime

    @classmethod
    def from_share(cls, share: ShareLink) -> ShareOut:
        return cls(
            id=share.id,
            token=share.token,
            url=f"/s/{share.token}",
            file_id=share.file_id,
            file_name=share.file.name if share.file else "",
            has_password=share.has_password,
            allow_download=share.allow_download,
            expires_at=share.expires_at,
            max_downloads=share.max_downloads,
            download_count=share.download_count,
            downloads_left=share_service.downloads_left(share),
            is_expired=share_service.is_expired(share),
            is_revoked=share_service.is_revoked(share),
            note=share.note,
            created_at=share.created_at,
        )


class SharePublicOut(BaseModel):
    """What an anonymous visitor may see before satisfying the link's conditions."""

    file_name: str
    size_bytes: int
    mime_type: str
    requires_password: bool
    allow_download: bool
    is_expired: bool
    is_revoked: bool
    downloads_left: int | None


class ShareAuthorizeRequest(BaseModel):
    password: str = ""


class ShareAuthorizeOut(BaseModel):
    download_token: str
    expires_in: int
