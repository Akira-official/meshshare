"""Schemas for the audit / activity log viewer."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class LogEntryOut(BaseModel):
    id: int
    timestamp: datetime
    category: str
    action: str
    status: str
    user_id: int | None
    username: str | None
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    user_agent: str | None
    message: str
    duration_ms: int | None


class LogPage(BaseModel):
    items: list[LogEntryOut]
    total: int
    limit: int
    offset: int
