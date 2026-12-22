"""Audit-log viewer tests."""

from __future__ import annotations

import uuid


def _viewer_client(admin_client, client):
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
    return client


def test_logs_require_manage_server(admin_client, client):
    viewer = _viewer_client(admin_client, client)
    assert viewer.get("/api/logs").status_code == 403


def test_logs_list_and_filter(admin_client):
    page = admin_client.get("/api/logs").json()
    assert page["total"] >= 1
    assert "items" in page and isinstance(page["items"], list)

    # There should be auth-category entries (logins happen throughout the suite).
    auth_page = admin_client.get("/api/logs", params={"category": "auth"}).json()
    assert all(item["category"] == "auth" for item in auth_page["items"])


def test_logs_capture_file_actions_with_ip(admin_client):
    # Trigger a file action, then confirm it is recorded with an actor and IP.
    fid = admin_client.post(
        "/api/files/folders", json={"name": f"L_{uuid.uuid4().hex[:8]}", "parent_id": None}
    ).json()["id"]
    admin_client.post(
        f"/api/files/folders/{fid}/upload", files={"file": ("x.txt", b"x", "text/plain")}
    )

    page = admin_client.get("/api/logs", params={"category": "file", "action": "upload"}).json()
    assert page["items"], "expected an upload log entry"
    entry = page["items"][0]
    assert entry["username"] is not None
    assert entry["ip_address"] is not None
    assert entry["target_type"] == "file"
