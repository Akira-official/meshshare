"""Storage-location configuration (a single-row table).

Lets the admin choose which disk/folder holds the actual file blobs, so a small system disk
(e.g. C:) can keep the app/database while large user files live on a roomy data disk (e.g. D:).
Empty ``custom_path`` = the default location inside the Mesh Share data directory.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin

STORAGE_ID = 1


class StorageConfig(Base, TimestampMixin):
    __tablename__ = "storage_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=STORAGE_ID)
    # Absolute path to the chosen storage root; empty = default (data-dir/storage).
    custom_path: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    last_moved_at: Mapped[datetime | None] = mapped_column(nullable=True)
