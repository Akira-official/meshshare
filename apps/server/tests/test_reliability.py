"""Regression tests for faults found in the 0.3.0 review."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.models.log import AuditLog
from app.models.mirror import MirrorConfig
from app.models.storage import File
from app.services import backup_service, mirror_service, storage, storage_service
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME


def make_folder(client, parent=None) -> int:
    r = client.post("/api/files/folders", json={"name": uuid.uuid4().hex, "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def put(client, folder: int, name: str, content: bytes = b"data"):
    return client.put(
        f"/api/files/folders/{folder}/upload-raw", params={"filename": name}, content=content
    )


@pytest.mark.parametrize("name", ["समाचार.mp4", "news – final.mp4", 'a"b.txt', "plain.txt"])
def test_any_filename_downloads(admin_client, name):
    file_id = put(admin_client, make_folder(admin_client), name).json()["id"]
    for query in ("", "?inline=1"):
        r = admin_client.get(f"/api/files/{file_id}/download{query}")
        assert r.status_code == 200
        assert r.content == b"data"


def test_shared_file_with_hindi_name_downloads(admin_client, client):
    file_id = put(admin_client, make_folder(admin_client), "समाचार.mp4").json()["id"]
    token = admin_client.post(f"/api/files/{file_id}/shares", json={}).json()["token"]
    t = client.post(f"/api/share/{token}/authorize", json={}).json()["download_token"]
    r = client.get(f"/api/share/{token}/download", params={"t": t})
    assert (r.status_code, r.content) == (200, b"data")


def test_reupload_after_delete(admin_client):
    folder = make_folder(admin_client)
    for _ in range(3):  # deleting the same name repeatedly must work too
        r = put(admin_client, folder, "intro.mp4")
        assert r.status_code == 201, r.text
        assert admin_client.delete(f"/api/files/{r.json()['id']}").status_code == 200


def test_trashed_folder_contents_are_unreachable(admin_client, client):
    outer = make_folder(admin_client)
    inner = make_folder(admin_client, outer)
    name = f"{uuid.uuid4().hex}.txt"
    file_id = put(admin_client, inner, name).json()["id"]
    token = admin_client.post(f"/api/files/{file_id}/shares", json={}).json()["token"]
    admin_client.delete(f"/api/files/folders/{outer}")

    assert admin_client.get(f"/api/files/{file_id}/download").status_code == 404
    assert admin_client.get(f"/api/files/folders/{inner}").status_code == 404
    assert admin_client.get("/api/files/search", params={"q": name}).json()["files"] == []
    assert client.get(f"/api/share/{token}").status_code == 404


def test_forged_forwarded_header_does_not_dodge_lockout(_app):
    attacker = TestClient(_app, client=("192.168.77.5", 5000))
    codes = [
        attacker.post(
            "/api/auth/login",
            json={"username": "nobody", "password": "wrong"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        ).status_code
        for i in range(7)
    ]
    assert codes[-1] == 429


def test_forged_forwarded_header_does_not_skip_device_approval(_app):
    settings = get_settings()
    settings.require_device_approval = True
    try:
        r = TestClient(_app, client=("192.168.77.6", 5000)).post(
            "/api/auth/login",
            json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD},
            headers={"X-Forwarded-For": "127.0.0.1"},
        )
        assert r.status_code == 403
    finally:
        settings.require_device_approval = False


@pytest.mark.parametrize("declare_length", [True, False])
def test_oversized_upload_never_lands_on_disk(admin_client, monkeypatch, declare_length):
    folder = make_folder(admin_client)
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1000)
    before = {p for p in storage.storage_root().rglob("*") if p.is_file()}
    body = b"x" * 5000
    content = body if declare_length else iter([body[:2500], body[2500:]])
    assert put(admin_client, folder, "big.bin", content).status_code == 413
    assert {p for p in storage.storage_root().rglob("*") if p.is_file()} == before
    assert not list(storage.staging_dir().glob("upload-*"))


def test_upload_refused_when_disk_is_full(admin_client, monkeypatch):
    folder = make_folder(admin_client)
    monkeypatch.setattr(storage, "free_bytes", lambda: 1000)
    assert put(admin_client, folder, "a.bin").status_code == 507


def test_active_content_is_not_executed_in_preview(admin_client):
    folder = make_folder(admin_client)
    page = put(admin_client, folder, "x.html", b"<script>1</script>").json()["id"]
    r = admin_client.get(f"/api/files/{page}/download?inline=1")
    assert r.headers["content-type"].startswith("text/plain")
    svg = put(admin_client, folder, "x.svg", b"<svg/>").json()["id"]
    r = admin_client.get(f"/api/files/{svg}/download?inline=1")
    assert "sandbox" in r.headers["content-security-policy"]


def test_text_download_is_streamed_with_its_length(admin_client):
    body = b"line\n" * 5000
    file_id = put(admin_client, make_folder(admin_client), "log.txt", body).json()["id"]
    r = admin_client.get(f"/api/files/{file_id}/download")
    assert "content-encoding" not in r.headers
    assert int(r.headers["content-length"]) == len(body)


def test_seeking_a_video_is_logged_once(admin_client):
    file_id = put(admin_client, make_folder(admin_client), "v.mp4", b"0123456789").json()["id"]
    for start in (0, 4, 8):
        admin_client.get(
            f"/api/files/{file_id}/download?inline=1", headers={"Range": f"bytes={start}-"}
        )
    with SessionLocal() as db:
        rows = db.query(AuditLog).filter_by(action="preview", target_id=str(file_id)).count()
    assert rows == 1


def test_no_db_connection_is_held_during_a_download(admin_client, monkeypatch):
    from app.api import fileresponse

    file_id = put(admin_client, make_folder(admin_client), "v.mp4").json()["id"]
    held = []
    original = fileresponse.StreamingFileResponse.__call__

    async def spy(self, scope, receive, send):
        held.append(engine.pool.checkedout())
        await original(self, scope, receive, send)

    monkeypatch.setattr(fileresponse.StreamingFileResponse, "__call__", spy)
    admin_client.get(f"/api/files/{file_id}/download")
    assert held == [0]


# ── storage on another disk ──────────────────────────────────────────────────


@pytest.fixture
def default_storage_after(_app):
    yield
    with SessionLocal() as db:
        config = db.get(MirrorConfig, 1)
        if config:
            config.enabled = False
            db.commit()
            mirror_service.refresh_state(db)
        storage_service.relocate(db, "")


@pytest.fixture(params=[True, False], ids=["same-disk", "other-disk"])
def disk(request, monkeypatch):
    monkeypatch.setattr(storage_service, "_same_disk", lambda _a, _b: request.param)


def test_files_survive_restore_and_restart_after_moving_storage(
    admin_client, tmp_path, default_storage_after, disk
):
    file_id = put(admin_client, make_folder(admin_client), "a.txt", b"KEEP").json()["id"]
    backup = backup_service.create_backup("t").name
    with SessionLocal() as db:
        storage_service.relocate(db, str(tmp_path / "disk2"))
    backup_service.restore_backup(backup, restored_by="t")
    with SessionLocal() as db:
        storage_service.refresh_state(db)  # what a restart does
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"KEEP"
    assert not list((tmp_path / "disk2").glob("*.before-restore-*"))


def test_mirror_resync_follows_moved_storage(admin_client, tmp_path, default_storage_after):
    file_id = put(admin_client, make_folder(admin_client), "m.txt", b"MIRROR").json()["id"]
    with SessionLocal() as db:
        storage_service.relocate(db, str(tmp_path / "disk2"))
        mirror_service.update_config(db, enabled=True, target_path=str(tmp_path / "mirror"))
        assert mirror_service.full_resync(db)["files_copied"] > 0
        key = db.get(File, file_id).storage_key
    assert (tmp_path / "mirror" / "storage" / key).read_bytes() == b"MIRROR"


def test_failed_move_to_another_disk_changes_nothing(
    admin_client, tmp_path, monkeypatch, default_storage_after
):
    file_id = put(admin_client, make_folder(admin_client), "a.txt", b"SAFE").json()["id"]
    monkeypatch.setattr(storage_service, "_same_disk", lambda _a, _b: False)
    real, calls = storage_service.shutil.copy2, []

    def flaky(src, dst):
        calls.append(dst)
        if len(calls) > 1:
            raise OSError("drive unplugged")
        return real(src, dst)

    monkeypatch.setattr(storage_service.shutil, "copy2", flaky)
    put(admin_client, make_folder(admin_client), "b.txt", b"SAFE2")
    root = storage.storage_root()
    with SessionLocal() as db, pytest.raises(storage_service.StorageError, match="unplugged"):
        storage_service.relocate(db, str(tmp_path / "disk2"))
    assert storage.storage_root() == root
    assert not [p for p in Path(tmp_path / "disk2").rglob("*") if p.is_file()]
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"SAFE"


def test_failed_restore_keeps_current_files(admin_client, monkeypatch):
    file_id = put(admin_client, make_folder(admin_client), "a.txt", b"NOW").json()["id"]
    backup = backup_service.create_backup("t").name

    def boom():
        raise OSError("disk error")

    monkeypatch.setattr(backup_service, "_reconcile_restored_database", boom)
    with pytest.raises(backup_service.BackupError, match="files were kept"):
        backup_service.restore_backup(backup, restored_by="t")
    assert admin_client.get(f"/api/files/{file_id}/download").content == b"NOW"
