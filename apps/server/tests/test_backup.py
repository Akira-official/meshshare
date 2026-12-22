"""Backup & restore tests, including the zip-slip protection."""

from __future__ import annotations

import io
import json
import uuid
import zipfile

from app.core.paths import get_data_paths


def test_backup_requires_permission(admin_client, client):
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
    assert client.get("/api/backups").status_code == 403
    assert client.post("/api/backups", json={}).status_code == 403


def test_create_and_list_backup(admin_client):
    r = admin_client.post("/api/backups", json={"label": "manual"})
    assert r.status_code == 201, r.text
    name = r.json()["name"]
    assert name.endswith(".zip")

    listing = admin_client.get("/api/backups").json()
    assert any(b["name"] == name for b in listing)

    # It can be downloaded as a real zip.
    dl = admin_client.get(f"/api/backups/{name}/download")
    assert dl.status_code == 200
    assert zipfile.is_zipfile(io.BytesIO(dl.content))


def test_full_restore_round_trip(admin_client):
    token = uuid.uuid4().hex[:10]
    fid = admin_client.post(
        "/api/files/folders", json={"name": f"BK_{token}", "parent_id": None}
    ).json()["id"]
    admin_client.post(
        f"/api/files/folders/{fid}/upload",
        files={"file": (f"keep_{token}.txt", b"BACKUP", "text/plain")},
    )

    # Snapshot, then destroy the data.
    name = admin_client.post("/api/backups", json={}).json()["name"]
    assert admin_client.delete(f"/api/files/folders/{fid}").status_code == 200
    assert all(f["id"] != fid for f in admin_client.get("/api/files/folders").json()["folders"])

    # Restore brings the folder (and its file) back.
    assert admin_client.post(f"/api/backups/{name}/restore").status_code == 200
    root = admin_client.get("/api/files/folders").json()
    assert any(f["id"] == fid for f in root["folders"]), "restored folder should reappear"

    contents = admin_client.get(f"/api/files/folders/{fid}").json()
    assert any(f["name"] == f"keep_{token}.txt" for f in contents["files"])


def test_restore_rejects_zip_slip(admin_client):
    """A malicious archive with a path-traversal member must be refused before it can write."""
    paths = get_data_paths()
    evil_name = "meshshare-backup-99999999-999999-evil.zip"
    evil_path = paths.backups_dir / evil_name

    buf = io.BytesIO()
    with zipfile.ZipFile(evil_path, "w") as zf:
        zf.writestr(
            "manifest.json", json.dumps({"app_version": "x", "created_at": "", "file_count": 0})
        )
        zf.writestr("meshshare.db", b"not-a-real-db")
        zf.writestr("../../evil_escape.txt", b"pwned")  # zip-slip attempt
    buf.close()

    r = admin_client.post(f"/api/backups/{evil_name}/restore")
    assert r.status_code == 400, r.text
    # The traversal target must never have been written outside the data dir.
    assert not (paths.root.parent.parent / "evil_escape.txt").exists()


def test_backup_name_traversal_rejected(admin_client):
    # A crafted name must not be accepted for download/restore/delete.
    assert admin_client.get("/api/backups/..%2f..%2fmeshshare.db/download").status_code in (
        400,
        404,
    )
    assert admin_client.post("/api/backups/not-a-backup.txt/restore").status_code in (400, 404)
