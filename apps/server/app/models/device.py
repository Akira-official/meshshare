"""Device model.

A "device" is a physical machine/browser identified by an opaque cookie token. Before any
account can sign in from a device, that device must be **approved by an administrator** — even
with valid credentials, an unknown device is held in ``pending`` and denied a session. This is
the network-level gate that keeps a media channel's files off unauthorized machines.

The server host itself (loopback) is trusted automatically so the Owner can bootstrap.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.columns import enum_column
from app.models.enums import DeviceStatus
from app.models.mixins import TimestampMixin


class Device(Base, TimestampMixin):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Opaque token stored in the client's persistent `ms_device` cookie.
    device_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    # A friendly label (derived from user-agent, editable by an admin).
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)

    status: Mapped[DeviceStatus] = mapped_column(
        enum_column(DeviceStatus, length=16),
        default=DeviceStatus.PENDING,
        nullable=False,
        index=True,
    )

    # The first account that tried to sign in from this device (for the admin's context).
    first_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    first_username: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    first_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(nullable=True)

    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
