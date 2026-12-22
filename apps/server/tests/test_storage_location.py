"""Storage-location tests: choose a disk/folder for file blobs and migrate existing files to it.

The HTTP endpoints are loopback-locked (server-PC only), so — like the mirror tests — the
migration behaviour is driven through the service layer, and the endpoint is only checked for
its 403 lock. The storage base is process-global, so it is reset to default after each test.
"""

from __future__ import annotations

import uuid

import pytest

from app.core.database import SessionLocal
from app.core.paths import get_data_paths
from app.services import storage, storage_service
from app.services.storage_service import StorageError


@pytest.fixture(autouse=True)
def _reset_storage(_app):
    yield
    with SessionLocal() as db:
        storage_service.relocate(db, "")  # back to the default location


def _folder(client, name: str) -> int:
    r = client.post("/api/files/folders", json={"name": name, "parent_id": None})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _upload(client, folder_id: int, filename: str, content: bytes) -> int:
    r = client.post(
        f"/api/files/folders/{folder_id}/upload",
        files={"file": (filename, content, "text/plain")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_storage_endpoint_is_loopback_only(admin_client):
    # admin_client's request host is "testclient" (not loopback) -> blocked, even as Owner.
    assert admin_client.get("/api/storage").status_code == 403
    assert admin_client.put("/api/storage", json={"target_path": ""}).status_code == 403


def test_relocate_moves_existing_files_and_serves_from_new_disk(admin_client, tmp_path):
    fid = _folder(admin_client, f"Move_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, fid, "keep.txt", b"IMPORTANT-DATA")

    new_dir = tmp_path / f"meshstore_{uuid.uuid4().hex[:6]}"
    with SessionLocal() as db:
        config, moved = storage_service.relocate(db, str(new_dir))
    assert config.custom_path == str(new_dir.resolve())
    assert moved >= 1

    # The physical blob now lives under the new location...
    assert (new_dir / "storage").exists()
    assert any((new_dir / "storage").rglob("*"))
    assert storage.storage_root("storage") == new_dir.resolve() / "storage"
    # ...and the file still downloads correctly from there.
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"IMPORTANT-DATA"

    # A brand-new upload also lands on the new disk and reads back.
    new_id = _upload(admin_client, fid, "fresh.txt", b"NEW")
    assert admin_client.get(f"/api/files/{new_id}/download").content == b"NEW"
    assert any((new_dir / "storage").rglob("*"))


def test_reset_to_default_moves_files_back(admin_client, tmp_path):
    fid = _folder(admin_client, f"Back_{uuid.uuid4().hex[:8]}")
    file_id = _upload(admin_client, fid, "roundtrip.txt", b"ROUND-TRIP")

    with SessionLocal() as db:
        storage_service.relocate(db, str(tmp_path / "elsewhere"))
    with SessionLocal() as db:
        _config, moved = storage_service.relocate(db, "")
    assert moved >= 1
    assert storage.storage_root("storage") == get_data_paths().storage_dir
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"ROUND-TRIP"


def test_relocate_rejects_relative_path():
    with SessionLocal() as db, pytest.raises(StorageError, match="absolute"):
        storage_service.relocate(db, "relative/dir")
