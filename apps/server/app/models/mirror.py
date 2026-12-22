"""Mirror-drive configuration (a single-row table).

A "mirror" is a separate drive/folder on the **server (admin) PC** into which every stored file
is copied in real time, as a protective second copy. It is deliberately never served over the
LAN — Mesh Share has no endpoint that reads from the mirror, so it is only reachable by someone
physically at the admin PC. Configuration is likewise restricted to the server PC (loopback).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin

MIRROR_ID = 1


class MirrorConfig(Base, TimestampMixin):
    __tablename__ = "mirror_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=MIRROR_ID)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Absolute path to the mirror root on the server PC (e.g. "E:\\MeshShareMirror").
    target_path: Mapped[str] = mapped_column(String(1024), default="", nullable=False)

    status: Mapped[str] = mapped_column(
        String(16), default="idle", nullable=False
    )  # idle|active|error
    last_error: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_activity_at: Mapped[datetime | None] = mapped_column(nullable=True)

    files_mirrored: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    bytes_mirrored: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
