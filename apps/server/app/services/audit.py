"""Audit-log helper.

A single ``record`` entry point writes to the unified ``audit_logs`` table so every part of
the system logs consistently (spec: "Everything must be logged. Nothing should be lost.").
Request context (IP, user-agent) is pulled from the FastAPI request when available.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session as OrmSession

from app.core.net import client_ip
from app.models.enums import LogCategory, LogStatus
from app.models.log import AuditLog


def record(
    db: OrmSession,
    *,
    category: LogCategory,
    action: str,
    status: LogStatus = LogStatus.SUCCESS,
    user_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    request: Request | None = None,
    old_value: dict[str, Any] | None = None,
    new_value: dict[str, Any] | None = None,
    message: str = "",
    duration_ms: int | None = None,
) -> AuditLog:
    """Create and add an audit entry. The caller commits as part of its transaction."""
    entry = AuditLog(
        category=category,
        action=action,
        status=status,
        user_id=user_id,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent") if request else None,
        old_value=old_value,
        new_value=new_value,
        message=message,
        duration_ms=duration_ms,
    )
    db.add(entry)
    return entry
