"""Real-time notification hub over WebSockets.

Request handlers run in a threadpool (sync), while WebSocket sends are async on the event loop.
The hub bridges the two: ``push()`` can be called from any sync handler and schedules the
broadcast onto the loop thread-safely. Events are targeted — e.g. device-approval alerts go only
to connections whose user holds ``MANAGE_DEVICES``.
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from starlette.websockets import WebSocket

from app.core.logging import get_logger
from app.core.time import utcnow
from app.models.enums import Permission

logger = get_logger(__name__)


@dataclass
class _Connection:
    websocket: WebSocket
    user_id: int
    permissions: Permission


@dataclass
class NotificationHub:
    _connections: list[_Connection] = field(default_factory=list)
    _loop: asyncio.AbstractEventLoop | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, websocket: WebSocket, *, user_id: int, permissions: Permission) -> None:
        await websocket.accept()
        with self._lock:
            self._connections.append(_Connection(websocket, user_id, permissions))

    def disconnect(self, websocket: WebSocket) -> None:
        with self._lock:
            self._connections = [c for c in self._connections if c.websocket is not websocket]

    def push(
        self,
        event_type: str,
        *,
        title: str,
        message: str,
        level: str = "info",
        require_permission: Permission | None = None,
        to_user_id: int | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Schedule a broadcast. Safe to call from sync request handlers."""
        if self._loop is None:
            return
        event = {
            "type": event_type,
            "title": title,
            "message": message,
            "level": level,
            "timestamp": _iso(utcnow()),
            "data": data or {},
        }
        try:
            asyncio.run_coroutine_threadsafe(
                self._broadcast(event, require_permission, to_user_id), self._loop
            )
        except RuntimeError:
            # Loop not running (e.g. during shutdown) — drop the event silently.
            pass

    async def _broadcast(
        self, event: dict[str, Any], require_permission: Permission | None, to_user_id: int | None
    ) -> None:
        with self._lock:
            targets = list(self._connections)

        for conn in targets:
            if to_user_id is not None and conn.user_id != to_user_id:
                continue
            if require_permission is not None:
                has = (
                    Permission.ADMINISTRATOR in conn.permissions
                    or require_permission in conn.permissions
                )
                if not has:
                    continue
            try:
                await conn.websocket.send_json(event)
            except Exception:  # noqa: BLE001 - drop dead sockets, never fail a broadcast
                self.disconnect(conn.websocket)


def _iso(value: datetime) -> str:
    return value.isoformat()


# Process-wide singleton.
hub = NotificationHub()
