"""Host-monitoring endpoint tests."""

from __future__ import annotations

import uuid


def test_monitoring_snapshot_for_authorized(admin_client):
    snap = admin_client.get("/api/monitoring").json()
    assert 0 <= snap["cpu"]["percent"] <= 100
    assert snap["memory"]["total"] > 0
    assert snap["disk"]["total"] > 0
    assert "temperatures" in snap
    assert snap["process_count"] >= 1


def test_monitoring_denied_without_permission(admin_client, client):
    # Viewer role lacks VIEW_MONITORING.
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
    assert client.get("/api/monitoring").status_code == 403
