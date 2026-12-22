"""Share links.

A share link grants access to a single file to someone *without an account*, protected by any
combination of: a password (Argon2-hashed), an expiry time, and a maximum download count.
Nothing about the file is exposed until the link's conditions are satisfied, and the download
count is enforced atomically so a limit can never be exceeded by concurrent requests.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.mixins import TimestampMixin


class ShareLink(Base, TimestampMixin):
    __tablename__ = "share_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Public, unguessable slug used in the share URL (/s/<token>).
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)

    file_id: Mapped[int] = mapped_column(
        ForeignKey("files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    max_downloads: Mapped[int | None] = mapped_column(Integer, nullable=True)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # False = view-only (preview allowed, no download).
    allow_download: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    file = relationship("File")

    @property
    def has_password(self) -> bool:
        return self.password_hash is not None
