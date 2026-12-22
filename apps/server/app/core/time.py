"""Datetime helpers.

SQLite has no real timezone support and returns naive datetimes even for
``DateTime(timezone=True)`` columns. To compare stored timestamps against the current time
safely (and portably with PostgreSQL, which returns aware datetimes), we always compare in
UTC and treat any naive value read from the database as already being UTC.
"""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def as_aware_utc(value: datetime) -> datetime:
    """Return ``value`` as timezone-aware UTC, assuming naive values are already UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
