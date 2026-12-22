"""WebSocket endpoint for live notifications.

The socket authenticates with the same httpOnly access cookie as the REST API (sent on the WS
handshake). Unauthenticated or expired connections are closed immediately. The connection is
otherwise read-only from the client's side — it exists to receive pushed events.
"""

from __future__ import annotations

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.security import decode_access_token
from app.models.user import User
from app.services.notifications import hub

router = APIRouter()


def _authenticate(websocket: WebSocket) -> User | None:
    token = websocket.cookies.get(get_settings().access_cookie_name)
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        if payload.get("type") != "access":
            return None
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None

    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            return None
        # Resolve permissions while the session is open.
        return _detach(user)


def _detach(user: User) -> User:
    # Touch the lazy relationship so effective_permissions works after the session closes.
    _ = user.effective_permissions
    return user


@router.websocket("/ws")
async def notifications_socket(websocket: WebSocket) -> None:
    user = _authenticate(websocket)
    if user is None:
        await websocket.close(code=1008)  # policy violation
        return

    await hub.connect(websocket, user_id=user.id, permissions=user.effective_permissions)
    try:
        while True:
            # No client messages expected; this keeps the socket open and detects close.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(websocket)
