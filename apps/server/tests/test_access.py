"""Folder access rules, upload limit, storage totals and password changes."""

from __future__ import annotations

import json
import secrets

import pytest
from fastapi.testclient import TestClient

from app.api.deps import require_loopback
from app.core.config import get_settings
from app.core.paths import get_data_paths

PASSWORD = "Member-Pw-123!"  # noqa: S105 - test-only credential


def _role_id(admin, name: str) -> int:
    return next(r["id"] for r in admin.get("/api/roles").json() if r["name"] == name)


def _member(app, admin, role_ids: list[int]) -> tuple[int, TestClient]:
    name = f"u{secrets.token_hex(4)}"
    r = admin.post(
        "/api/users",
        json={
            "username": name,
            "display_name": name,
            "password": PASSWORD,
            "role_ids": role_ids,
        },
    )
    assert r.status_code == 201, r.text
    client = TestClient(app)
    login = client.post("/api/auth/login", json={"username": name, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return r.json()["id"], client


def _folder(admin, parent: int | None = None) -> int:
    r = admin.post(
        "/api/files/folders", json={"name": f"f{secrets.token_hex(4)}", "parent_id": parent}
    )
    return r.json()["id"]


def _limit(client, folder: int, *grants: tuple[str, int, str], restricted: bool = True):
    return client.put(
        f"/api/files/folders/{folder}/access",
        json={
            "restricted": restricted,
            "grants": [{"kind": k, "id": i, "level": lv} for k, i, lv in grants],
        },
    )


def _upload(client, folder: int, name: str = "a.txt", body: bytes = b"hello"):
    return client.put(
        f"/api/files/folders/{folder}/upload-raw", params={"filename": name}, content=body
    )


def test_restricting_a_folder_covers_its_contents_and_can_be_lifted(_app, admin_client):
    staff = _role_id(admin_client, "Staff")
    allowed_id, allowed = _member(_app, admin_client, [staff])
    _, other = _member(_app, admin_client, [staff])
    folder = _folder(admin_client)
    child = _folder(admin_client, folder)
    file_id = _upload(admin_client, child).json()["id"]

    r = _limit(admin_client, folder, ("user", allowed_id, "view"))
    assert r.status_code == 200, r.text
    assert r.json()["restricted"] is True
    assert admin_client.get(f"/api/files/folders/{child}/access").json()["inherited_from"]

    assert allowed.get(f"/api/files/{file_id}/download").status_code == 200
    assert _upload(allowed, child).status_code == 403  # view only
    assert other.get(f"/api/files/folders/{child}").status_code == 403
    assert other.get(f"/api/files/{file_id}/download").status_code == 403
    assert folder not in [f["id"] for f in other.get("/api/files/folders").json()["folders"]]

    assert _limit(admin_client, folder, ("user", allowed_id, "edit")).status_code == 200
    assert _upload(allowed, child, "b.txt").status_code in (200, 201)

    assert _limit(admin_client, folder, restricted=False).status_code == 200
    assert other.get(f"/api/files/folders/{child}").status_code == 200


def test_deleting_the_last_allowed_person_keeps_the_folder_closed(_app, admin_client):
    staff = _role_id(admin_client, "Staff")
    allowed_id, _ = _member(_app, admin_client, [staff])
    _, other = _member(_app, admin_client, [staff])
    folder = _folder(admin_client)
    assert _limit(admin_client, folder, ("user", allowed_id, "edit")).status_code == 200

    assert admin_client.delete(f"/api/users/{allowed_id}").status_code == 200
    state = admin_client.get(f"/api/files/folders/{folder}/access").json()
    assert state["restricted"] is True
    assert state["grants"] == []
    assert other.get(f"/api/files/folders/{folder}").status_code == 403


def test_managing_access_needs_permission_and_cannot_exceed_or_lose_your_own(_app, admin_client):
    staff = _role_id(admin_client, "Staff")
    folder = _folder(admin_client)
    member_id, member = _member(_app, admin_client, [staff])
    assert member.get(f"/api/files/folders/{folder}/access").status_code == 403
    assert _limit(member, folder, ("user", member_id, "edit")).status_code == 403

    r = admin_client.post(
        "/api/roles",
        json={
            "name": f"Lead{secrets.token_hex(3)}",
            "rank": 35,
            "permissions": ["VIEW", "DOWNLOAD", "COMMENT", "MANAGE_PERMISSIONS"],
        },
    )
    assert r.status_code == 201, r.text
    role_id = r.json()["id"]
    lead_id, lead = _member(_app, admin_client, [role_id])
    # Holds view-only rights, so can't grant itself or anyone else editing.
    assert _limit(lead, folder, ("user", lead_id, "edit")).status_code == 403
    # Can't lock itself out by accident.
    assert _limit(lead, folder, ("user", member_id, "view")).status_code == 403
    assert admin_client.get(f"/api/files/folders/{folder}/access").json()["restricted"] is False
    # Can't touch, or even read, the rule of a folder it can't open.
    assert _limit(admin_client, folder, ("user", member_id, "view")).status_code == 200
    assert lead.get(f"/api/files/folders/{folder}/access").status_code == 403
    assert _limit(lead, folder, restricted=False).status_code == 403
    # Other tests count the default roles.
    assert admin_client.delete(f"/api/users/{lead_id}").status_code == 200
    assert admin_client.delete(f"/api/roles/{role_id}").status_code == 200


def test_unknown_person_is_rejected_and_nothing_changes(admin_client):
    folder = _folder(admin_client)
    assert _limit(admin_client, folder, ("user", 999_999, "view")).status_code == 403
    assert admin_client.get(f"/api/files/folders/{folder}/access").json()["restricted"] is False


@pytest.fixture
def keep_limit(_app):
    settings = get_settings()
    before = settings.max_upload_bytes
    yield
    settings.max_upload_bytes = before
    _app.dependency_overrides.pop(require_loopback, None)
    (get_data_paths().root / "runtime_settings.json").unlink(missing_ok=True)


def test_upload_limit_applies_at_once_and_is_saved(_app, admin_client, keep_limit):
    _app.dependency_overrides[require_loopback] = lambda: None
    folder = _folder(admin_client)
    r = admin_client.put("/api/storage/upload-limit", json={"max_upload_bytes": 1024**2})
    assert r.status_code == 200, r.text
    assert _upload(admin_client, folder, "big.bin", b"x" * (1024**2 + 1)).status_code == 413
    saved = json.loads((get_data_paths().root / "runtime_settings.json").read_text())
    assert saved["max_upload_bytes"] == 1024**2
    bad = admin_client.put("/api/storage/upload-limit", json={"max_upload_bytes": 0})
    assert bad.status_code == 422


def test_users_list_reports_real_storage(_app, admin_client):
    user_id, member = _member(_app, admin_client, [_role_id(admin_client, "Staff")])
    folder = _folder(admin_client)
    assert _upload(member, folder, "v.txt", b"x" * 100).status_code in (200, 201)
    assert _upload(member, folder, "v.txt", b"y" * 50).status_code in (200, 201)
    row = next(u for u in admin_client.get("/api/users").json() if u["id"] == user_id)
    assert row["storage_used_bytes"] == 150  # the current version and the older one


def test_changing_password_signs_out_other_devices_only(_app, admin_client):
    _, here = _member(_app, admin_client, [_role_id(admin_client, "Staff")])
    name = here.get("/api/auth/me").json()["username"]
    with TestClient(_app) as elsewhere:
        elsewhere.post("/api/auth/login", json={"username": name, "password": PASSWORD})
        wrong = {"current_password": "nope", "new_password": "Another-Pw-456!"}
        assert here.post("/api/auth/password", json=wrong).status_code == 400
        right = {"current_password": PASSWORD, "new_password": "Another-Pw-456!"}
        assert here.post("/api/auth/password", json=right).status_code == 200
        assert here.post("/api/auth/refresh").status_code == 200
        assert elsewhere.post("/api/auth/refresh").status_code == 401
