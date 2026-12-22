"""Device-authorization tests.

The general suite runs with approval disabled (see conftest). Here we flip it on to prove the
gate: a valid account from an unknown device is held pending until an admin approves it.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME


@pytest.fixture
def approval_required():
    settings = get_settings()
    settings.require_device_approval = True
    try:
        yield
    finally:
        settings.require_device_approval = False


def _login(client, username=ADMIN_USERNAME, password=ADMIN_PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_unknown_device_is_pending_then_approved(_app, admin_client, approval_required):
    # admin_client authenticated during fixture setup (approval was off) — still valid now.
    attacker = TestClient(_app)  # fresh device, no cookies

    # 1) Valid credentials, unknown device -> blocked pending, no session issued.
    r = _login(attacker)
    assert r.status_code == 403, r.text
    assert "approval" in r.json()["detail"].lower()
    assert attacker.get("/api/auth/me").status_code == 401  # no session

    # 2) The device reports itself pending.
    assert attacker.get("/api/devices/me").json()["status"] == "pending"

    # 3) Admin approves the newest pending device (the attacker's).
    pending = admin_client.get("/api/devices", params={"status_filter": "pending"}).json()
    assert pending, "expected a pending device"
    device_id = pending[0]["id"]
    assert admin_client.post(f"/api/devices/{device_id}/approve").status_code == 200

    # 4) Now the same device can sign in.
    assert _login(attacker).status_code == 200
    assert attacker.get("/api/auth/me").json()["username"] == ADMIN_USERNAME


def test_blocked_device_cannot_login(_app, admin_client, approval_required):
    attacker = TestClient(_app)
    _login(attacker)  # creates pending device
    device_id = admin_client.get("/api/devices", params={"status_filter": "pending"}).json()[0][
        "id"
    ]

    assert admin_client.post(f"/api/devices/{device_id}/block").status_code == 200
    r = _login(attacker)
    assert r.status_code == 403
    assert "blocked" in r.json()["detail"].lower()


def test_device_approval_toggle_via_api(_app, admin_client):
    # Default is open-LAN: valid credentials are enough for anyone on the network.
    assert admin_client.get("/api/devices/settings").json()["require_device_approval"] is False

    # Flip the gate on via the API: a fresh device is now held pending.
    r = admin_client.put("/api/devices/settings", json={"require_device_approval": True})
    assert r.status_code == 200 and r.json()["require_device_approval"] is True
    try:
        newcomer = TestClient(_app)
        assert _login(newcomer).status_code == 403
    finally:
        # Flip it back off: the same (pending) device is promoted and signs straight in.
        r = admin_client.put("/api/devices/settings", json={"require_device_approval": False})
        assert r.status_code == 200 and r.json()["require_device_approval"] is False
    assert _login(newcomer).status_code == 200

    # The choice is persisted for the next boot.
    from app.core.config import get_settings, load_runtime_overrides

    settings = get_settings()
    load_runtime_overrides(settings)
    assert settings.require_device_approval is False


def test_non_admin_cannot_manage_devices(admin_client, client):
    roles = admin_client.get("/api/roles").json()
    viewer = next(r for r in roles if r["name"] == "Viewer")
    username = f"v_{uuid.uuid4().hex[:8]}"
    admin_client.post(
        "/api/users",
        json={
            "username": username,
            "display_name": "V",
            "password": "Passw0rd!",
            "role_ids": [viewer["id"]],
        },
    )
    client.post("/api/auth/login", json={"username": username, "password": "Passw0rd!"})
    assert client.get("/api/devices").status_code == 403
    assert client.get("/api/devices/settings").status_code == 403
    assert (
        client.put("/api/devices/settings", json={"require_device_approval": True}).status_code
        == 403
    )
