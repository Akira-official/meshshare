"""Notification hub + WebSocket tests."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from app.models.enums import Permission
from app.services.notifications import NotificationHub


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.accepted = False

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)


def test_hub_targets_by_permission():
    async def run():
        hub = NotificationHub()
        admin_ws, staff_ws = _FakeWS(), _FakeWS()
        await hub.connect(admin_ws, user_id=1, permissions=Permission.MANAGE_DEVICES)
        await hub.connect(staff_ws, user_id=2, permissions=Permission.VIEW)
        await hub._broadcast({"type": "x"}, Permission.MANAGE_DEVICES, None)
        return admin_ws.sent, staff_ws.sent

    admin_sent, staff_sent = asyncio.run(run())
    assert len(admin_sent) == 1  # holder of MANAGE_DEVICES receives it
    assert len(staff_sent) == 0  # everyone else does not


def test_hub_targets_specific_user():
    async def run():
        hub = NotificationHub()
        a, b = _FakeWS(), _FakeWS()
        await hub.connect(a, user_id=10, permissions=Permission.ADMINISTRATOR)
        await hub.connect(b, user_id=20, permissions=Permission.ADMINISTRATOR)
        await hub._broadcast({"type": "dm"}, None, 20)
        return a.sent, b.sent

    a_sent, b_sent = asyncio.run(run())
    assert len(a_sent) == 0 and len(b_sent) == 1


def test_ws_rejects_unauthenticated(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws") as ws:
            ws.receive_json()


def test_ws_receives_upload_event(admin_client):
    with admin_client.websocket_connect("/ws") as ws:
        fid = admin_client.post(
            "/api/files/folders", json={"name": f"WS_{uuid.uuid4().hex[:8]}", "parent_id": None}
        ).json()["id"]
        admin_client.post(
            f"/api/files/folders/{fid}/upload", files={"file": ("w.txt", b"x", "text/plain")}
        )
        event = ws.receive_json()
        assert event["type"] in {"file_uploaded", "share_created", "device_pending"}
        assert "title" in event and "timestamp" in event
