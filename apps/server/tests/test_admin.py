"""User and role administration tests."""

from __future__ import annotations

import uuid


def _uniq(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def test_default_roles_and_catalog(admin_client):
    assert len(admin_client.get("/api/roles").json()) == 8
    assert len(admin_client.get("/api/roles/permissions/catalog").json()) == 21


def test_create_role_and_user_lifecycle(admin_client):
    role_name = _uniq("Contractor")
    r = admin_client.post(
        "/api/roles",
        json={
            "name": role_name,
            "color": "#00A8FC",
            "rank": 25,
            "permissions": ["VIEW", "DOWNLOAD"],
        },
    )
    assert r.status_code == 201, r.text
    role_id = r.json()["id"]

    username = _uniq("user")
    r = admin_client.post(
        "/api/users",
        json={
            "username": username,
            "display_name": "Test",
            "password": "Passw0rd!",
            "role_ids": [role_id],
        },
    )
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]

    # A role that is still assigned cannot be deleted.
    assert admin_client.delete(f"/api/roles/{role_id}").status_code == 400

    # Detach the role, then both delete cleanly.
    assert admin_client.patch(f"/api/users/{user_id}", json={"role_ids": []}).status_code == 200
    assert admin_client.delete(f"/api/users/{user_id}").status_code == 200
    assert admin_client.delete(f"/api/roles/{role_id}").status_code == 200


def test_cannot_disable_self(admin_client):
    me = admin_client.get("/api/auth/me").json()
    assert (
        admin_client.patch(f"/api/users/{me['id']}", json={"status": "disabled"}).status_code == 400
    )


def test_system_role_permissions_are_locked(admin_client):
    roles = admin_client.get("/api/roles").json()
    owner = next(r for r in roles if r["name"] == "Owner")
    # Structural change to a system role is rejected...
    assert (
        admin_client.patch(f"/api/roles/{owner['id']}", json={"permissions": ["VIEW"]}).status_code
        == 400
    )
    # ...but cosmetic changes are allowed.
    assert (
        admin_client.patch(f"/api/roles/{owner['id']}", json={"description": "Boss"}).status_code
        == 200
    )


def test_duplicate_username_conflict(admin_client):
    username = _uniq("dupe")
    body = {"username": username, "display_name": "A", "password": "Passw0rd!", "role_ids": []}
    assert admin_client.post("/api/users", json=body).status_code == 201
    assert admin_client.post("/api/users", json=body).status_code == 409


def test_non_admin_cannot_manage(admin_client, client):
    # Create a low-privilege user (Viewer) and confirm they are blocked from admin APIs.
    roles = admin_client.get("/api/roles").json()
    viewer = next(r for r in roles if r["name"] == "Viewer")
    username = _uniq("viewer")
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
    assert client.get("/api/users").status_code == 403
    assert client.post("/api/roles", json={"name": "x", "permissions": []}).status_code == 403
