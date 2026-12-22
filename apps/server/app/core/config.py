"""Application settings.

Settings are loaded from environment variables (prefixed ``MESHSHARE_``) and an optional
``.env`` file. Security-sensitive values (JWT secret) are generated and persisted to the
data directory on first run so a fresh install is secure by default without manual setup.
"""

from __future__ import annotations

import json
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import get_data_paths


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MESHSHARE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Application ───────────────────────────────────────────────────────────
    app_name: str = "Mesh Share"
    environment: Literal["development", "production"] = "production"
    debug: bool = False

    # ── Network ───────────────────────────────────────────────────────────────
    # Bind to all interfaces so other PCs on the LAN can reach the server.
    host: str = "0.0.0.0"  # noqa: S104 - intentional: LAN server must be reachable
    port: int = 8765

    # ── Database ──────────────────────────────────────────────────────────────
    # If empty, a local SQLite database inside the data directory is used.
    database_url: str = ""

    # ── Security ──────────────────────────────────────────────────────────────
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 30
    refresh_token_ttl_days: int = 7
    remember_me_ttl_days: int = 30

    # ── Device authorization ──────────────────────────────────────────────────
    # When true, a device must be approved by an admin before any account can sign in from
    # it. Defaults to OFF (open LAN): anyone on the network with a valid username & password
    # can sign in — like classic local sharing, but without Windows' guest-account blocks.
    # Admins can flip this at runtime from the Devices page; the choice is persisted in the
    # data directory and survives restarts.
    require_device_approval: bool = False
    device_cookie_name: str = "ms_device"
    device_cookie_ttl_days: int = 365

    # ── Auth cookies ──────────────────────────────────────────────────────────
    access_cookie_name: str = "ms_access"
    refresh_cookie_name: str = "ms_refresh"
    # LAN clients typically reach the server over plain HTTP, so Secure defaults off.
    # Set true when serving behind HTTPS. SameSite=Lax mitigates CSRF for top-level POSTs.
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

    # ── CORS ──────────────────────────────────────────────────────────────────
    # Clients are LAN browsers on arbitrary 192.168.x.x / .local hosts. We reflect
    # any origin but keep credentials working via a regex allowlist for private ranges.
    cors_allow_origin_regex: str = (
        r"^http://(localhost|127\.0\.0\.1|meshshare\.local|"
        r"(10|127)\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
        r"192\.168\.\d{1,3}\.\d{1,3}|"
        r"172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$"
    )

    # ── Uploads ───────────────────────────────────────────────────────────────
    max_upload_bytes: int = 10 * 1024 * 1024 * 1024  # 10 GiB default ceiling

    # ── Backups ───────────────────────────────────────────────────────────────
    # Background scheduler that runs automatic backups. Disabled in tests.
    backup_scheduler_enabled: bool = True

    # Background worker that copies stored files to the secure mirror drive. Off in tests.
    mirror_worker_enabled: bool = True

    # Announce http://meshshare.local on the LAN so the address survives IP changes.
    mdns_enabled: bool = True

    @computed_field  # type: ignore[prop-decorator]
    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_path = get_data_paths().database_file
        # SQLAlchemy expects forward slashes even on Windows.
        return f"sqlite:///{db_path.as_posix()}"

    def ensure_jwt_secret(self) -> str:
        """Return the JWT secret, generating and persisting one on first run."""
        if self.jwt_secret:
            return self.jwt_secret

        secret_file = get_data_paths().root / ".jwt_secret"
        if secret_file.exists():
            self.jwt_secret = secret_file.read_text(encoding="utf-8").strip()
        else:
            self.jwt_secret = secrets.token_urlsafe(64)
            secret_file.write_text(self.jwt_secret, encoding="utf-8")
        return self.jwt_secret


# Settings an admin can change at runtime from the UI. They are persisted here (inside the
# data directory, so they ride along in backups) and win over env/defaults on the next boot.
_RUNTIME_KEYS: dict[str, type] = {"require_device_approval": bool, "max_upload_bytes": int}


def _runtime_settings_file() -> Path:
    return get_data_paths().root / "runtime_settings.json"


def load_runtime_overrides(settings: Settings) -> None:
    file = _runtime_settings_file()
    if not file.exists():
        return
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for key, kind in _RUNTIME_KEYS.items():
        value = data.get(key)
        if type(value) is kind:  # exact: a bool is also an int
            setattr(settings, key, value)


def persist_runtime_overrides(settings: Settings) -> None:
    payload = {key: getattr(settings, key) for key in _RUNTIME_KEYS}
    _runtime_settings_file().write_text(json.dumps(payload, indent=2), encoding="utf-8")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_jwt_secret()
    load_runtime_overrides(settings)
    return settings
