"""Pytest fixtures.

Each test run gets an isolated data directory (temp SQLite DB + storage) via
``MESHSHARE_DATA_DIR``, set before any app module is imported so the engine and paths bind to
it. The app's own bootstrap seeds the default roles and Owner account.
"""

from __future__ import annotations

import os
import tempfile

os.environ.setdefault("MESHSHARE_DATA_DIR", tempfile.mkdtemp(prefix="meshshare-tests-"))
# Default device approval off so the general suite logs in freely; the device tests flip it on.
os.environ.setdefault("MESHSHARE_REQUIRE_DEVICE_APPROVAL", "false")
# The scheduler thread is tested directly (deterministically); keep it off in the suite.
os.environ.setdefault("MESHSHARE_BACKUP_SCHEDULER_ENABLED", "false")
# The mirror worker is driven directly via drain() in tests; keep the thread off.
os.environ.setdefault("MESHSHARE_MIRROR_WORKER_ENABLED", "false")
# Tests must not announce themselves on the real network.
os.environ.setdefault("MESHSHARE_MDNS_ENABLED", "false")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models.user import User  # noqa: E402

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "AdminPw123!"  # noqa: S105 - deterministic test-only credential


@pytest.fixture(scope="session")
def _app():
    app = create_app()
    with TestClient(app):  # runs startup -> init_database()
        # Pin a known password on the seeded owner for deterministic logins.
        with SessionLocal() as db:
            admin = db.scalar(select(User).where(User.username == ADMIN_USERNAME))
            admin.password_hash = hash_password(ADMIN_PASSWORD)
            db.commit()
        yield app


@pytest.fixture
def client(_app):
    """A fresh, unauthenticated client (isolated cookie jar) on the session-wide database."""
    with TestClient(_app) as c:
        yield c


@pytest.fixture
def admin_client(_app):
    """A separate client (independent cookie jar) authenticated as the Owner.

    Deliberately does NOT reuse the ``client`` fixture, so a test can hold both an admin and a
    non-admin session at once without their cookies colliding.
    """
    with TestClient(_app) as c:
        r = c.post("/api/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
        assert r.status_code == 200, r.text
        yield c
