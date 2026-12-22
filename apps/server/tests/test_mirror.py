"""Secure mirror-drive tests: config validation, real copy-on-write, resync, and the
admin-PC-only (loopback) security lock."""

from __future__ import annotations

import uuid

import pytest

from app.core.database import SessionLocal
from app.core.paths import get_data_paths
from app.services import mirror_service
from app.services.mirror_service import MirrorError


@pytest.fixture(autouse=True)
def _reset_mirror(_app):
    """Ensure the schema exists and the mirror is left disabled + queue cleared after each test."""
    yield
    with SessionLocal() as db:
        mirror_service.update_config(db, enabled=False)
    while not mirror_service._queue.empty():
        mirror_service._queue.get_nowait()


@pytest.fixture
def mirror_dir(tmp_path):
    target = tmp_path / "mirror"
    with SessionLocal() as db:
        mirror_service.update_config(db, target_path=str(target), enabled=True)
    return target


def _folder(client, name, parent=None):
    return client.post("/api/files/folders", json={"name": name, "parent_id": parent}).json()["id"]


def _upload(client, fid, filename, content):
    return client.post(
        f"/api/files/folders/{fid}/upload", files={"file": (filename, content, "text/plain")}
    )


# ── security: loopback-only ───────────────────────────────────────────────────


def test_mirror_config_is_loopback_only(admin_client):
    # admin_client's request host is "testclient" (not loopback) -> blocked, even as Owner.
    assert admin_client.get("/api/mirror").status_code == 403
    assert admin_client.put("/api/mirror", json={"enabled": False}).status_code == 403
    assert admin_client.post("/api/mirror/resync").status_code == 403


# ── config validation ────────────────────────────────────────────────────────


def test_mirror_rejects_bad_paths():
    with SessionLocal() as db:
        with pytest.raises(MirrorError):
            mirror_service.update_config(db, target_path="relative/only")  # not absolute
        inside_data = str(get_data_paths().storage_dir / "nested")
        with pytest.raises(MirrorError):
            mirror_service.update_config(db, target_path=inside_data)  # inside data dir
        mirror_service.update_config(db, target_path="", enabled=False)
        with pytest.raises(MirrorError):
            mirror_service.update_config(db, enabled=True)  # enabling without a path


# ── real-time mirroring ──────────────────────────────────────────────────────


def test_upload_is_copied_to_mirror(admin_client, mirror_dir):
    fid = _folder(admin_client, f"M_{uuid.uuid4().hex[:8]}")
    assert _upload(admin_client, fid, "secret.txt", b"MIRROR-ME").status_code == 201

    mirror_service.drain()  # process the queued copy synchronously

    stored = [p.read_bytes() for p in (mirror_dir / "storage").rglob("*") if p.is_file()]
    assert b"MIRROR-ME" in stored, "uploaded file should appear on the mirror drive"


def test_full_resync_copies_existing_files(admin_client, tmp_path):
    fid = _folder(admin_client, f"R_{uuid.uuid4().hex[:8]}")
    _upload(admin_client, fid, "a.txt", b"AAAA")
    _upload(admin_client, fid, "b.txt", b"BBBB")

    target = tmp_path / "resync"
    with SessionLocal() as db:
        mirror_service.update_config(db, target_path=str(target), enabled=True)
        result = mirror_service.full_resync(db)

    assert result["files_copied"] >= 2
    stored = [p.read_bytes() for p in (target / "storage").rglob("*") if p.is_file()]
    assert b"AAAA" in stored and b"BBBB" in stored
