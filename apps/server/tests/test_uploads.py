"""Resumable upload tests, including the ways a real network interrupts one."""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid

import pytest

from app.services import storage, upload_service
from tests.test_reliability import make_folder

DATA = os.urandom(9 * 1024 * 1024 + 123)  # spans several internal write blocks


def start(client, folder, name="film.mp4", size=9 * 1024 * 1024 + 123, fingerprint="fp"):
    return client.post(
        "/api/uploads",
        json={"folder_id": folder, "filename": name, "size": size, "fingerprint": fingerprint},
    )


def send(client, upload_id, offset, body):
    return client.put(f"/api/uploads/{upload_id}", params={"offset": offset}, content=body)


def finish(client, upload_id):
    return client.post(f"/api/uploads/{upload_id}/complete")


def test_chunked_upload_round_trip(admin_client):
    up = start(admin_client, make_folder(admin_client)).json()
    half = len(DATA) // 2
    assert send(admin_client, up["id"], 0, DATA[:half]).json()["received"] == half
    assert send(admin_client, up["id"], half, DATA[half:]).json()["received"] == len(DATA)
    done = finish(admin_client, up["id"])
    assert done.status_code == 200, done.text
    assert done.json()["checksum_sha256"] == hashlib.sha256(DATA).hexdigest()
    assert admin_client.get(f"/api/files/{done.json()['id']}/download").content == DATA
    # The answer got lost and the client asks again: same file, no error, no duplicate.
    assert finish(admin_client, up["id"]).json() == done.json()
    assert not list(storage.staging_dir().glob(f"{up['id']}*"))


@pytest.mark.parametrize("server_restarted", [False, True])
def test_reselecting_the_file_resumes(admin_client, server_restarted):
    folder = make_folder(admin_client)
    up = start(admin_client, folder).json()
    send(admin_client, up["id"], 0, DATA[:5_000_000])
    if server_restarted:
        upload_service._hashers.clear()
    again = start(admin_client, folder).json()
    assert (again["id"], again["received"]) == (up["id"], 5_000_000)
    send(admin_client, up["id"], 5_000_000, DATA[5_000_000:])
    body = finish(admin_client, up["id"]).json()
    assert body["checksum_sha256"] == hashlib.sha256(DATA).hexdigest()


def test_a_different_file_does_not_resume(admin_client):
    folder = make_folder(admin_client)
    first = start(admin_client, folder, fingerprint="one").json()["id"]
    assert start(admin_client, folder, fingerprint="two").json()["id"] != first


def test_wrong_offset_reports_where_to_continue(admin_client):
    up = start(admin_client, make_folder(admin_client)).json()
    send(admin_client, up["id"], 0, DATA[:1000])
    r = send(admin_client, up["id"], 5000, b"zzz")
    assert (r.status_code, r.headers["x-upload-received"]) == (409, "1000")
    r = finish(admin_client, up["id"])
    assert (r.status_code, r.headers["x-upload-received"]) == (409, "1000")


def test_cannot_send_more_than_declared(admin_client):
    up = start(admin_client, make_folder(admin_client), size=10).json()
    assert send(admin_client, up["id"], 0, b"x" * 11).status_code == 413


def test_uploads_are_private_and_need_permission(admin_client, client):
    folder = make_folder(admin_client)
    up = start(admin_client, folder).json()
    viewer = next(r for r in admin_client.get("/api/roles").json() if r["name"] == "Viewer")
    name = f"v_{uuid.uuid4().hex[:8]}"
    admin_client.post(
        "/api/users",
        json={
            "username": name,
            "display_name": "V",
            "password": "Passw0rd!",
            "role_ids": [viewer["id"]],
        },
    )
    client.post("/api/auth/login", json={"username": name, "password": "Passw0rd!"})
    assert client.get(f"/api/uploads/{up['id']}").status_code == 404
    assert send(client, up["id"], 0, b"x").status_code == 404
    assert start(client, folder).status_code == 403
    assert client.get("/api/uploads/..%2f..%2fx").status_code == 404


def test_cancel_removes_partial_data(admin_client):
    up = start(admin_client, make_folder(admin_client)).json()
    send(admin_client, up["id"], 0, DATA[:1000])
    assert admin_client.delete(f"/api/uploads/{up['id']}").status_code == 200
    assert not list(storage.staging_dir().glob(f"{up['id']}*"))
    assert admin_client.get(f"/api/uploads/{up['id']}").status_code == 404


def test_dropped_and_stalled_connections(_app):
    """A dead connection keeps what it delivered, and a stalled one is taken over."""

    async def scenario() -> None:
        session = upload_service.start(
            user_id=1, folder_id=1, filename="f", size=len(DATA), fingerprint=uuid.uuid4().hex
        )

        async def drops():
            yield DATA[:5_000_000]
            raise ConnectionError

        with pytest.raises(ConnectionError):
            await upload_service.append(session, 0, drops())
        have = upload_service.received(session.id)
        assert 0 < have <= 5_000_000

        async def stalls():
            yield DATA[have : have + 1000]
            await asyncio.sleep(3600)

        stuck = asyncio.ensure_future(upload_service.append(session, have, stalls()))
        await asyncio.sleep(0.05)

        async def rest(offset: int):
            yield DATA[offset:]

        # The client reconnects; the server must not wait for the stalled connection to time out.
        try:
            await asyncio.wait_for(upload_service.append(session, have, rest(have)), 5)
        except upload_service.OffsetMismatchError as exc:
            await upload_service.append(session, exc.received, rest(exc.received))
        with pytest.raises(asyncio.CancelledError):
            await stuck
        blob = await upload_service.finish(session)
        assert blob.checksum_sha256 == hashlib.sha256(DATA).hexdigest()
        storage.delete_blob(blob.storage_key)

    asyncio.run(scenario())
