"""Audit / activity log viewer (requires MANAGE_SERVER).

Reads the append-only ``audit_logs`` table that the whole system writes to — every login,
permission change, and file movement, with the acting user and originating IP. Supports
filtering by category/action/status/user, full-text on the message, a date window, and
keyset-free offset pagination (fine for a single-node LAN deployment).
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select

from app.api.deps import DbSession, require_permission
from app.models.enums import LogCategory, LogStatus, Permission
from app.models.log import AuditLog
from app.models.user import User
from app.schemas.logs import LogEntryOut, LogPage

router = APIRouter(prefix="/logs", tags=["logs"])

RequireViewLogs = Depends(require_permission(Permission.MANAGE_SERVER))


@router.get("", response_model=LogPage)
def list_logs(
    db: DbSession,
    _actor: User = RequireViewLogs,
    category: LogCategory | None = None,
    status: LogStatus | None = None,
    action: str | None = None,
    user_id: int | None = None,
    q: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> LogPage:
    filters = []
    if category is not None:
        filters.append(AuditLog.category == category)
    if status is not None:
        filters.append(AuditLog.status == status)
    if action:
        filters.append(AuditLog.action == action)
    if user_id is not None:
        filters.append(AuditLog.user_id == user_id)
    if q:
        filters.append(AuditLog.message.ilike(f"%{q}%"))
    if date_from is not None:
        filters.append(AuditLog.timestamp >= date_from)
    if date_to is not None:
        filters.append(AuditLog.timestamp <= date_to)

    total = db.scalar(select(func.count()).select_from(AuditLog).where(*filters)) or 0

    # Join usernames in one query to avoid N+1.
    rows = db.execute(
        select(AuditLog, User.username)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(*filters)
        .order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        LogEntryOut(
            id=log.id,
            timestamp=log.timestamp,
            category=log.category.value,
            action=log.action,
            status=log.status.value,
            user_id=log.user_id,
            username=username,
            target_type=log.target_type,
            target_id=log.target_id,
            ip_address=log.ip_address,
            user_agent=log.user_agent,
            message=log.message,
            duration_ms=log.duration_ms,
        )
        for log, username in rows
    ]
    return LogPage(items=items, total=total, limit=limit, offset=offset)
