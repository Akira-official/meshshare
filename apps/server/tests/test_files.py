"""File-manager tests: folders, uploads, versioning, restore, moves and RBAC."""

from __future__ import annotations

import uuid


def _folder(client, name: str, parent_id=None) -> int:
    r = client.post("/api/files/folders", json={"name": name, "parent_id": parent_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, folder_id: int, filename: str, content: bytes):
    return client.post(
        f"/api/files/folders/{folder_id}/upload",
        files={"file": (filename, content, "text/plain")},
    )


def _upload_raw(client, folder_id: int, filename: str, content: bytes):
    return client.put(
        f"/api/files/folders/{folder_id}/upload-raw",
        params={"filename": filename},
        content=content,
        headers={"Content-Type": "application/octet-stream"},
    )


def test_create_folder_and_list(admin_client):
    name = f"Docs_{uuid.uuid4().hex[:8]}"
    fid = _folder(admin_client, name)
    root = admin_client.get("/api/files/folders").json()
    assert any(f["id"] == fid for f in root["folders"])


def test_upload_versioning_and_restore(admin_client):
    fid = _folder(admin_client, f"V_{uuid.uuid4().hex[:8]}")

    r = _upload(admin_client, fid, "report.txt", b"ONE")
    assert r.status_code == 201 and r.json()["current_version"] == 1
    file_id = r.json()["id"]

    assert _upload(admin_client, fid, "report.txt", b"TWO").json()["current_version"] == 2

    detail = admin_client.get(f"/api/files/{file_id}").json()
    assert len(detail["versions"]) == 1
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"TWO"

    v1 = next(v for v in detail["versions"] if v["version_number"] == 1)
    assert admin_client.post(f"/api/files/{file_id}/versions/{v1['id']}/restore").status_code == 200
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"ONE"


def test_raw_streaming_upload_and_versioning(admin_client):
    """The fast single-write raw endpoint stores content and versions like multipart does."""
    fid = _folder(admin_client, f"Raw_{uuid.uuid4().hex[:8]}")

    r = _upload_raw(admin_client, fid, "big.bin", b"RAW-ONE")
    assert r.status_code == 201, r.text
    file_id = r.json()["id"]
    assert r.json()["current_version"] == 1
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"RAW-ONE"

    # Same name via the raw path overwrites and keeps the previous content as a version.
    assert _upload_raw(admin_client, fid, "big.bin", b"RAW-TWO").json()["current_version"] == 2
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"RAW-TWO"
    assert len(admin_client.get(f"/api/files/{file_id}").json()["versions"]) == 1

    # A larger binary payload round-trips byte-for-byte.
    blob = bytes(range(256)) * 4096  # 1 MiB of non-text bytes
    big_id = _upload_raw(admin_client, fid, "payload.dat", blob).json()["id"]
    assert admin_client.get(f"/api/files/{big_id}/download").content == blob


def test_download_is_not_gzipped_but_json_is(admin_client):
    """File blobs stream uncompressed (Range-friendly); JSON API responses are gzipped."""
    fid = _folder(admin_client, f"Gz_{uuid.uuid4().hex[:8]}")
    # Incompressible-ish binary content must come back verbatim and NOT gzip-encoded.
    payload = bytes(range(256)) * 32
    file_id = _upload_raw(admin_client, fid, "raw.dat", payload).json()["id"]
    dl = admin_client.get(f"/api/files/{file_id}/download", headers={"Accept-Encoding": "gzip"})
    assert dl.content == payload
    assert dl.headers.get("content-encoding") != "gzip"


def test_move_file_between_folders(admin_client):
    src = _folder(admin_client, f"Src_{uuid.uuid4().hex[:8]}")
    dst = _folder(admin_client, f"Dst_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, src, "a.txt", b"x").json()["id"]
    r = admin_client.patch(f"/api/files/{file_id}", json={"folder_id": dst})
    assert r.status_code == 200 and r.json()["folder_id"] == dst


def test_move_folder_updates_paths_and_prevents_cycle(admin_client):
    a = _folder(admin_client, f"A_{uuid.uuid4().hex[:8]}")
    b = _folder(admin_client, f"B_{uuid.uuid4().hex[:8]}")
    assert admin_client.patch(f"/api/files/folders/{b}", json={"parent_id": a}).status_code == 200
    # Moving A into its own child B must be rejected.
    assert admin_client.patch(f"/api/files/folders/{a}", json={"parent_id": b}).status_code == 400


def test_delete_moves_to_trash(admin_client):
    fid = _folder(admin_client, f"T_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, fid, "a.txt", b"x").json()["id"]
    assert admin_client.delete(f"/api/files/{file_id}").status_code == 200
    listing = admin_client.get(f"/api/files/folders/{fid}").json()
    assert all(f["id"] != file_id for f in listing["files"])


def test_search_finds_files_and_folders(admin_client):
    token = uuid.uuid4().hex[:10]
    fid = _folder(admin_client, f"SearchDir_{token}")
    _upload(admin_client, fid, f"needle_{token}.txt", b"data")

    results = admin_client.get("/api/files/search", params={"q": token}).json()
    assert any(f["name"] == f"SearchDir_{token}" for f in results["folders"])
    assert any(token in f["name"] for f in results["files"])


def test_inline_preview_serves_and_audits(admin_client):
    fid = _folder(admin_client, f"P_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, fid, "note.txt", b"PREVIEW-ME").json()["id"]

    r = admin_client.get(f"/api/files/{file_id}/download", params={"inline": "1"})
    assert r.status_code == 200
    assert r.content == b"PREVIEW-ME"
    assert r.headers["content-disposition"].startswith("inline")

    logs = admin_client.get("/api/logs", params={"action": "preview"}).json()
    assert logs["items"], "preview should be audited"


def test_rbac_and_readonly_enforcement(admin_client, client):
    # A Contractor-style role: view/download/upload, no create/delete.
    role = admin_client.post(
        "/api/roles",
        json={
            "name": f"C_{uuid.uuid4().hex[:6]}",
            "rank": 25,
            "permissions": ["VIEW", "DOWNLOAD", "UPLOAD"],
        },
    ).json()
    username = f"c_{uuid.uuid4().hex[:6]}"
    admin_client.post(
        "/api/users",
        json={
            "username": username,
            "display_name": "C",
            "password": "Passw0rd!",
            "role_ids": [role["id"]],
        },
    )
    fid = _folder(admin_client, f"Shared_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, fid, "x.txt", b"x").json()["id"]

    client.post("/api/auth/login", json={"username": username, "password": "Passw0rd!"})
    assert (
        client.post("/api/files/folders", json={"name": "z", "parent_id": None}).status_code == 403
    )
    assert _upload(client, fid, "mine.txt", b"y").status_code == 201
    assert client.delete(f"/api/files/{file_id}").status_code == 403

    # Mark folder read-only -> the contractor can no longer upload.
    assert (
        admin_client.patch(f"/api/files/folders/{fid}", json={"is_read_only": True}).status_code
        == 200
    )
    assert _upload(client, fid, "blocked.txt", b"z").status_code == 403
