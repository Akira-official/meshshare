"""Trash: listing, restoring and permanent deletion."""

from __future__ import annotations

import uuid

from app.core.database import SessionLocal
from app.models.storage import File, Folder
from app.services import storage, trash_service
from tests.test_reliability import make_folder, put


def trash(client):
    return client.get("/api/trash").json()["items"]


def test_restore_file(admin_client):
    folder = make_folder(admin_client)
    file_id = put(admin_client, folder, "a.txt", b"one").json()["id"]
    admin_client.delete(f"/api/files/{file_id}")
    item = next(i for i in trash(admin_client) if i["id"] == file_id and i["kind"] == "file")
    assert item["name"] == "a.txt"
    # The name was reused meanwhile, so the restored copy is renamed, never overwritten.
    put(admin_client, folder, "a.txt", b"two")
    assert admin_client.post(f"/api/trash/file/{file_id}/restore").status_code == 200
    names = {f["name"] for f in admin_client.get(f"/api/files/folders/{folder}").json()["files"]}
    assert names == {"a.txt", "a (restored).txt"}
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"one"


def test_restore_folder_with_contents(admin_client):
    outer = make_folder(admin_client)
    inner = make_folder(admin_client, outer)
    file_id = put(admin_client, inner, "a.txt").json()["id"]
    admin_client.delete(f"/api/files/{file_id}")
    admin_client.delete(f"/api/files/folders/{outer}")
    ids = {(i["kind"], i["id"]) for i in trash(admin_client)}
    assert ("folder", outer) in ids and ("file", file_id) not in ids
    assert admin_client.post(f"/api/trash/file/{file_id}/restore").status_code == 409
    assert admin_client.post(f"/api/trash/folder/{outer}/restore").status_code == 200
    assert admin_client.post(f"/api/trash/file/{file_id}/restore").status_code == 200
    assert admin_client.get(f"/api/files/{file_id}/download").status_code == 200


def test_purge_folder_frees_every_blob(admin_client):
    outer = make_folder(admin_client)
    inner = make_folder(admin_client, make_folder(admin_client, outer))
    put(admin_client, inner, "a.txt", b"v1")
    file_id = put(admin_client, inner, "a.txt", b"v2").json()["id"]
    with SessionLocal() as db:
        file = db.get(File, file_id)
        keys = [file.storage_key, *(v.storage_key for v in file.versions)]
    assert len(keys) == 2 and all(storage.blob_path(k) for k in keys)
    # Live items can't be purged, only trashed ones.
    assert admin_client.delete(f"/api/trash/folder/{outer}").status_code == 404
    admin_client.delete(f"/api/files/folders/{outer}")
    assert admin_client.delete(f"/api/trash/folder/{outer}").status_code == 200
    assert not any((storage.storage_root() / k).exists() for k in keys)
    with SessionLocal() as db:
        assert db.get(File, file_id) is None and db.get(Folder, inner) is None


def test_empty_trash_leaves_live_files(admin_client):
    folder = make_folder(admin_client)
    keep = put(admin_client, folder, "keep.txt", b"keep").json()["id"]
    gone = put(admin_client, folder, "gone.txt", b"gone").json()["id"]
    admin_client.delete(f"/api/files/{gone}")
    assert admin_client.delete("/api/trash").status_code == 200
    assert trash(admin_client) == []
    assert admin_client.get(f"/api/files/{keep}/download").content == b"keep"


def test_staff_can_neither_see_nor_purge(admin_client, client):
    file_id = put(admin_client, make_folder(admin_client), "a.txt").json()["id"]
    admin_client.delete(f"/api/files/{file_id}")
    role = next(r for r in admin_client.get("/api/roles").json() if r["name"] == "Staff")
    name = f"s_{uuid.uuid4().hex[:8]}"
    admin_client.post(
        "/api/users",
        json={
            "username": name,
            "display_name": "S",
            "password": "Passw0rd!",
            "role_ids": [role["id"]],
        },
    )
    client.post("/api/auth/login", json={"username": name, "password": "Passw0rd!"})
    assert trash(client) == []
    assert client.post(f"/api/trash/file/{file_id}/restore").status_code == 404
    assert client.delete("/api/trash").status_code == 403


def test_items_trashed_by_older_versions_are_upgraded(admin_client):
    folder = make_folder(admin_client)
    file_id = put(admin_client, folder, "old.txt").json()["id"]
    with SessionLocal() as db:
        db.get(File, file_id).deleted_at = db.get(File, file_id).created_at  # 0.3.0 behaviour
        db.commit()
        trash_service.release_legacy_names(db)
        db.commit()
    assert put(admin_client, folder, "old.txt").status_code == 201
    assert any(i["name"] == "old.txt" and i["id"] == file_id for i in trash(admin_client))
