"""Shared column helpers."""

from __future__ import annotations

import enum
from typing import TypeVar

from sqlalchemy import Enum as SAEnum

E = TypeVar("E", bound=enum.Enum)


def enum_column(enum_cls: type[E], length: int = 32) -> SAEnum:
    """A portable string-backed enum column that persists the member *value* (e.g. "active")
    and reads it back as the enum member. ``native_enum=False`` keeps it a CHECK-constrained
    VARCHAR so it behaves identically on SQLite and PostgreSQL."""
    return SAEnum(
        enum_cls,
        native_enum=False,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )
