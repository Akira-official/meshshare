"""Drives shared in place: nothing is copied, nothing outside or private is reachable."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

import pytest

from app.api.deps import require_loopback
from app.api.fileresponse import StreamingFileResponse
from app.core import activity
from app.core.database import SessionLocal
from app.core.paths import get_data_paths
from app.models.enums import READ_ONLY_PERMISSIONS, permission_names
from app.models.storage import File, Folder
from app.services import drive_service
from tests.test_access import _folder, _limit, _member, _role_id, _upload


@pytest.fixture
def on_server_pc(_app):
    _app.dependency_overrides[require_loopback] = lambda: None
    yield
    _app.dependency_overrides.pop(require_loopback)


@pytest.fixture
def disk(tmp_path) -> Path:
    root = tmp_path / "disk"
    (root / "Day 1" / "Camera A").mkdir(parents=True)
    (root / "Day 1" / "Camera A" / "clip.mp4").write_bytes(b"0123456789")
    (root / "note.txt").write_text("hello")
    (root / ".ssh").mkdir()
    (root / ".ssh" / "id").write_text("secret")
    (tmp_path / "outside.txt").write_text("secret")
    return root


@pytest.fixture
def share(admin_client, on_server_pc):
    ids: list[int] = []

    def _share(path: Path, **extra):
        r = admin_client.post(
            "/api/drives", json={"path": str(path), "name": f"d{secrets.token_hex(4)}", **extra}
        )
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
        return r.json()

    yield _share
    for drive_id in ids:
        admin_client.delete(f"/api/drives/{drive_id}")


def _items(client, drive: int, path: str = ""):
    return client.get(f"/api/drives/{drive}/items", params={"path": path})


def _get(client, drive: int, path: str, **kwargs):
    return client.get(f"/api/drives/{drive}/download", params={"path": path}, **kwargs)


def test_browse_and_stream_without_copying(admin_client, share, disk):
    with SessionLocal() as db:
        before = db.query(File).count()
    drive = share(disk)
    assert drive["is_drive"]
    assert drive["id"] in [
        f["id"] for f in admin_client.get("/api/files/folders").json()["folders"]
    ]

    top = _items(admin_client, drive["id"]).json()
    assert [f["name"] for f in top["folders"]] == ["Day 1"]  # .ssh is left out
    assert [f["name"] for f in top["files"]] == ["note.txt"]
    clip = _items(admin_client, drive["id"], "Day 1/Camera A").json()["files"][0]
    assert (clip["path"], clip["size_bytes"]) == ("Day 1/Camera A/clip.mp4", 10)

    assert _get(admin_client, drive["id"], clip["path"]).content == b"0123456789"
    part = _get(admin_client, drive["id"], clip["path"], headers={"Range": "bytes=4-"})
    assert (part.status_code, part.content) == (206, b"456789")

    # A change on the disk shows at once, and nothing was stored.
    (disk / "new.txt").write_text("x")
    assert "new.txt" in [f["name"] for f in _items(admin_client, drive["id"]).json()["files"]]
    with SessionLocal() as db:
        assert db.query(File).count() == before


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "Day 1/../../outside.txt",
        "..\\outside.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "note.txt:stream",
        "note.txt\0",
        ".ssh/id",
        "missing.txt",
        "Day 1",
    ],
)
def test_nothing_else_is_reachable(admin_client, share, disk, path):
    drive = share(disk)
    assert _get(admin_client, drive["id"], path).status_code == 404


@pytest.mark.skipif(os.name == "nt", reason="making links needs extra rights on Windows")
def test_links_cannot_lead_out(admin_client, share, disk, tmp_path):
    (disk / "way-out").symlink_to(tmp_path)
    drive = share(disk)
    assert "way-out" not in [f["name"] for f in _items(admin_client, drive["id"]).json()["folders"]]
    assert _items(admin_client, drive["id"], "way-out").status_code == 404
    assert _get(admin_client, drive["id"], "way-out/outside.txt").status_code == 404


def test_own_data_is_never_served(admin_client, share):
    data = get_data_paths().root
    refused = admin_client.post("/api/drives", json={"path": str(data), "name": "mine"})
    assert refused.status_code == 400

    drive = share(data.parent)  # like sharing the disk the data folder sits on
    listed = [f["name"] for f in _items(admin_client, drive["id"]).json()["folders"]]
    assert data.name not in listed
    assert _items(admin_client, drive["id"], data.name).status_code == 404
    assert _get(admin_client, drive["id"], f"{data.name}/meshshare.db").status_code == 404


def test_the_windows_drive_is_refused(admin_client, on_server_pc, disk, monkeypatch):
    windows = disk / "Windows"
    windows.mkdir()
    monkeypatch.setattr(drive_service, "_windows_dirs", lambda: [windows.resolve()])
    for path in (disk, windows):
        r = admin_client.post("/api/drives", json={"path": str(path), "name": "sys"})
        assert r.status_code == 400, r.text


def test_only_the_server_pc_can_share(admin_client, disk):
    assert admin_client.get("/api/drives/available").status_code == 403
    r = admin_client.post("/api/drives", json={"path": str(disk), "name": "x"})
    assert r.status_code == 403


def test_sharing_again_leaves_the_running_share_alone(admin_client, share, disk):
    drive = share(disk)
    again = admin_client.post("/api/drives", json={"path": str(disk), "name": "Other"})
    assert again.status_code == 409
    assert drive["name"] in again.json()["detail"]
    assert _get(admin_client, drive["id"], "note.txt").text == "hello"


def test_access_rules_apply(_app, admin_client, share, disk):
    viewer = _role_id(admin_client, "Viewer")
    guest = _role_id(admin_client, "Guest")
    _, reader = _member(_app, admin_client, [viewer])
    _, looker = _member(_app, admin_client, [guest])

    drive = share(disk)["id"]
    assert _get(reader, drive, "note.txt").status_code == 200
    assert _items(looker, drive).status_code == 200
    assert _get(looker, drive, "note.txt").status_code == 403  # guests may look, not download

    assert _limit(admin_client, drive, ("role", guest, "view")).status_code == 200
    assert _items(reader, drive).status_code == 403
    assert drive not in [f["id"] for f in reader.get("/api/files/folders").json()["folders"]]
    assert _get(looker, drive, "note.txt").status_code == 200


def test_restricted_from_the_start(_app, admin_client, share, disk):
    _, reader = _member(_app, admin_client, [_role_id(admin_client, "Viewer")])
    drive = share(disk, restricted=True)["id"]
    assert _items(reader, drive).status_code == 403
    assert _items(admin_client, drive).status_code == 200


def test_read_only_for_owners_too(admin_client, share, disk):
    drive = share(disk)
    assert set(drive["my_permissions"]) == set(permission_names(READ_ONLY_PERMISSIONS))
    other = _folder(admin_client)
    file_id = _upload(admin_client, other).json()["id"]
    folders = "/api/files/folders"
    attempts = [
        _upload(admin_client, drive["id"]),
        admin_client.post(folders, json={"name": "x", "parent_id": drive["id"]}),
        admin_client.patch(f"{folders}/{other}", json={"parent_id": drive["id"]}),
        admin_client.patch(f"/api/files/{file_id}", json={"folder_id": drive["id"]}),
        admin_client.patch(f"{folders}/{drive['id']}", json={"parent_id": other}),
        admin_client.delete(f"{folders}/{drive['id']}"),
    ]
    assert [a.status_code for a in attempts] == [403] * 6


def test_stop_sharing_keeps_the_files(admin_client, share, disk):
    drive = share(disk)["id"]
    assert admin_client.delete(f"/api/drives/{drive}").status_code == 200
    assert (disk / "note.txt").read_text() == "hello"
    assert _items(admin_client, drive).status_code == 404
    with SessionLocal() as db:
        assert db.get(Folder, drive) is None
    # An ordinary folder can't be dropped this way.
    assert admin_client.delete(f"/api/drives/{_folder(admin_client)}").status_code == 404


def test_unplugged_drive_says_so_and_comes_back(admin_client, share, disk):
    drive = share(disk)["id"]
    away = disk.with_name("unplugged")
    disk.rename(away)
    assert _items(admin_client, drive).status_code == 503
    assert _get(admin_client, drive, "note.txt").status_code == 503
    away.rename(disk)
    assert _items(admin_client, drive).status_code == 200


def test_file_that_grows_while_sending(admin_client, share, disk, monkeypatch):
    """A recording in progress must not break the download: send the size that was announced."""
    drive = share(disk)["id"]
    clip = disk / "rec.mp4"
    clip.write_bytes(b"a" * 100)
    original = StreamingFileResponse.set_stat_headers

    def grow(self, stat_result):
        original(self, stat_result)
        with clip.open("ab") as out:
            out.write(b"b" * 50)

    monkeypatch.setattr(StreamingFileResponse, "set_stat_headers", grow)
    r = _get(admin_client, drive, "rec.mp4")
    assert r.headers["content-length"] == "100"
    assert r.content == b"a" * 100


def test_transfers_are_counted(admin_client, share, disk, monkeypatch):
    drive = share(disk)["id"]
    monkeypatch.setattr(activity, "_last_finished", float("-inf"))
    assert admin_client.get("/api/transfers").json() == {"active": False, "running": 0}
    seen: list[int] = []
    original = StreamingFileResponse.set_stat_headers

    def look(self, stat_result):
        seen.append(activity.running())
        original(self, stat_result)

    monkeypatch.setattr(StreamingFileResponse, "set_stat_headers", look)
    _get(admin_client, drive, "note.txt")
    assert seen == [1]
    assert admin_client.get("/api/transfers").json() == {"active": True, "running": 0}  # settling


@pytest.mark.skipif(os.name != "nt", reason="lists Windows drive letters")
def test_windows_drives_are_listed(admin_client, on_server_pc):
    disks = admin_client.get("/api/drives/available").json()
    paths = [d["path"] for d in disks]
    assert os.environ["SystemDrive"].upper() + "\\" not in paths
    assert all(len(p) == 3 and p.endswith(":\\") for p in paths)
    whole = admin_client.post(
        "/api/drives", json={"path": os.environ["SystemDrive"] + "\\", "name": "sys"}
    )
    assert whole.status_code == 400


@pytest.mark.skipif(os.name != "nt", reason="Windows file attributes")
def test_hidden_windows_folders_stay_private(admin_client, share, disk):
    import ctypes

    secret = disk / "AppData"
    secret.mkdir()
    (secret / "Login Data").write_text("secret")
    ctypes.windll.kernel32.SetFileAttributesW(str(secret), 2)
    drive = share(disk)["id"]
    assert "AppData" not in [f["name"] for f in _items(admin_client, drive).json()["folders"]]
    assert _get(admin_client, drive, "AppData/Login Data").status_code == 404
    assert _get(admin_client, drive, "APPDAT~1/Login Data").status_code == 404
