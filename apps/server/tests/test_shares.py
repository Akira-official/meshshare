"""Share-link tests: creation, public flow, and the security conditions
(password, expiry, download limit, revoke, view-only)."""

from __future__ import annotations

import uuid


def _make_file(admin_client) -> int:
    fid = admin_client.post(
        "/api/files/folders", json={"name": f"S_{uuid.uuid4().hex[:8]}", "parent_id": None}
    ).json()["id"]
    return admin_client.post(
        f"/api/files/folders/{fid}/upload",
        files={"file": ("doc.txt", b"SHARED-CONTENT", "text/plain")},
    ).json()["id"]


def _download(client, token: str, dl_token: str):
    return client.get(f"/api/share/{token}/download", params={"t": dl_token})


def test_share_create_requires_share_permission(admin_client, client):
    file_id = _make_file(admin_client)
    roles = admin_client.get("/api/roles").json()
    viewer = next(r for r in roles if r["name"] == "Viewer")  # no SHARE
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
    assert client.post(f"/api/files/{file_id}/shares", json={}).status_code == 403


def test_open_share_full_download_flow(admin_client, client):
    file_id = _make_file(admin_client)
    share = admin_client.post(f"/api/files/{file_id}/shares", json={}).json()
    token = share["token"]

    info = client.get(f"/api/share/{token}").json()
    assert info["file_name"] == "doc.txt" and info["requires_password"] is False

    dl = client.post(f"/api/share/{token}/authorize", json={}).json()
    r = _download(client, token, dl["download_token"])
    assert r.status_code == 200 and r.content == b"SHARED-CONTENT"


def test_password_protected_share(admin_client, client):
    file_id = _make_file(admin_client)
    token = admin_client.post(f"/api/files/{file_id}/shares", json={"password": "letmein"}).json()[
        "token"
    ]

    assert client.get(f"/api/share/{token}").json()["requires_password"] is True
    # Wrong password rejected, correct password authorizes.
    assert (
        client.post(f"/api/share/{token}/authorize", json={"password": "nope"}).status_code == 401
    )
    dl = client.post(f"/api/share/{token}/authorize", json={"password": "letmein"})
    assert dl.status_code == 200


def test_download_limit_is_enforced(admin_client, client):
    file_id = _make_file(admin_client)
    token = admin_client.post(f"/api/files/{file_id}/shares", json={"max_downloads": 1}).json()[
        "token"
    ]

    dl = client.post(f"/api/share/{token}/authorize", json={}).json()["download_token"]
    assert _download(client, token, dl).status_code == 200  # 1st ok
    assert _download(client, token, dl).status_code == 410  # limit reached

    # Once exhausted, even authorize refuses.
    assert client.post(f"/api/share/{token}/authorize", json={}).status_code == 410


def test_view_only_share_blocks_download(admin_client, client):
    file_id = _make_file(admin_client)
    token = admin_client.post(
        f"/api/files/{file_id}/shares", json={"allow_download": False}
    ).json()["token"]
    dl = client.post(f"/api/share/{token}/authorize", json={}).json()["download_token"]

    # Download blocked, inline preview allowed.
    assert client.get(f"/api/share/{token}/download", params={"t": dl}).status_code == 403
    assert (
        client.get(f"/api/share/{token}/download", params={"t": dl, "inline": "1"}).status_code
        == 200
    )


def test_revoked_share_is_gone(admin_client, client):
    file_id = _make_file(admin_client)
    created = admin_client.post(f"/api/files/{file_id}/shares", json={}).json()
    assert admin_client.delete(f"/api/shares/{created['id']}").status_code == 200
    # A revoked link is indistinguishable from a non-existent one.
    assert client.get(f"/api/share/{created['token']}").status_code == 404


def test_download_requires_valid_token(admin_client, client):
    file_id = _make_file(admin_client)
    token = admin_client.post(f"/api/files/{file_id}/shares", json={}).json()["token"]
    # A forged/absent download token is rejected.
    assert client.get(f"/api/share/{token}/download", params={"t": "forged"}).status_code == 403
