"""Authentication flow tests."""

from __future__ import annotations

from argon2.exceptions import VerificationError

from app.core import security
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_me_requires_auth(client):
    assert client.get("/api/auth/me").status_code == 401


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": "nope"})
    assert r.status_code == 401


def test_login_sets_cookies_and_me_works(client):
    r = client.post(
        "/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == ADMIN_USERNAME
    assert "MANAGE_SERVER" in body["permissions"]
    assert "ms_access" in client.cookies and "ms_refresh" in client.cookies
    assert client.get("/api/auth/me").json()["username"] == ADMIN_USERNAME


def test_refresh_rotates_and_keeps_session(admin_client):
    assert admin_client.post("/api/auth/refresh").status_code == 200
    assert admin_client.get("/api/auth/me").status_code == 200


def test_sessions_lists_current(admin_client):
    sessions = admin_client.get("/api/auth/sessions").json()
    assert len(sessions) >= 1
    assert any(s["current"] for s in sessions)


def test_logout_clears_session(admin_client):
    assert admin_client.post("/api/auth/logout").status_code == 200
    assert admin_client.get("/api/auth/me").status_code == 401


class _LowMemoryHasher:
    """Fails like Argon2 does when Windows can't provide its 64 MB."""

    def __init__(self, real, failures: int) -> None:
        self._real, self.failures = real, failures

    def verify(self, *args):
        if self.failures:
            self.failures -= 1
            raise VerificationError("Memory allocation error")
        return self._real.verify(*args)

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_sign_in_survives_a_short_memory_shortage(client, monkeypatch):
    monkeypatch.setattr(security, "_HASH_RETRY_SECONDS", 0)
    monkeypatch.setattr(security, "_hasher", _LowMemoryHasher(security._hasher, failures=2))
    r = client.post(
        "/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
    )
    assert r.status_code == 200, r.text


def test_sign_in_explains_a_lasting_memory_shortage(client, monkeypatch):
    monkeypatch.setattr(security, "_HASH_RETRY_SECONDS", 0)
    monkeypatch.setattr(security, "_hasher", _LowMemoryHasher(security._hasher, failures=99))
    r = client.post(
        "/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
    )
    assert r.status_code == 503
    assert "memory" in r.json()["detail"]
