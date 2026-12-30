"""FastAPI application factory.

The same process serves two audiences:

* the JSON API under ``/api`` (consumed by the React app), and
* the built React app itself as static files (so LAN browsers just open the host URL).

In development the React app is served by Vite on its own port, so the static mount is
skipped when the build output is absent.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.gzip import CompressibleGZipMiddleware
from app.api.middleware import SecurityHeadersMiddleware
from app.api.router import api_router
from app.api.routes import ws as ws_routes
from app.core.activity import TransferCounter
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import ServerBusyError
from app.db.bootstrap import init_database
from app.services.backup_scheduler import BackupScheduler
from app.services.mirror_service import MirrorWorker
from app.services.network_service import MdnsAnnouncer
from app.services.notifications import hub as notification_hub

logger = get_logger(__name__)


def _web_dist_dir() -> Path | None:
    """Locate the built React app, if it has been bundled next to the server."""
    candidates: list[Path] = []
    # Explicit override set by the desktop shell in packaged mode.
    if env_dir := os.environ.get("MESHSHARE_WEB_DIR"):
        candidates.append(Path(env_dir))
    candidates += [
        Path(__file__).resolve().parent / "web",  # packaged: bundled into the app
        Path(__file__).resolve().parents[2] / "web" / "dist",  # dev monorepo layout
    ]
    for candidate in candidates:
        if (candidate / "index.html").exists():
            return candidate
    return None


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info("Mesh Share backend v%s starting", __version__)
    init_database()

    # Apply the configured storage location (may point at a different disk) before serving.
    from app.core.database import SessionLocal
    from app.services import storage_service, upload_service

    with SessionLocal() as db:
        storage_service.refresh_state(db)
        db.commit()
    upload_service.sweep_abandoned()

    # Let the notification hub schedule broadcasts onto this running loop from sync handlers.
    notification_hub.bind_loop(asyncio.get_running_loop())

    scheduler: BackupScheduler | None = None
    if settings.backup_scheduler_enabled:
        scheduler = BackupScheduler()
        scheduler.start()
    app.state.backup_scheduler = scheduler

    mirror_worker: MirrorWorker | None = None
    if settings.mirror_worker_enabled:
        mirror_worker = MirrorWorker()
        mirror_worker.start()
    app.state.mirror_worker = mirror_worker

    mdns: MdnsAnnouncer | None = None
    if settings.mdns_enabled:
        mdns = MdnsAnnouncer(settings.port)
        mdns.start()
    app.state.mdns = mdns

    logger.info("Listening on http://%s:%s", settings.host, settings.port)
    yield

    if mdns is not None:
        mdns.stop()
    if scheduler is not None:
        scheduler.stop()
    if mirror_worker is not None:
        mirror_worker.stop()
    logger.info("Mesh Share backend shutting down")


def _server_busy(_request: Request, _exc: Exception) -> JSONResponse:
    logger.error("Out of memory: a password could not be checked")
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "The server PC is out of memory. Close some programs on it and try again."
        },
        headers={"Retry-After": "5"},
    )


def create_app() -> FastAPI:
    configure_logging(logging.DEBUG if get_settings().debug else logging.INFO)
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=_lifespan,
    )
    app.state.settings = settings

    # Order matters: outermost first. Security headers wrap everything; gzip compresses only
    # compressible text/JSON responses (the SPA bundle, API JSON) and streams file blobs &
    # media through untouched so downloads keep Range support and waste no CPU.
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(CompressibleGZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=settings.cors_allow_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-MeshShare-Device"],
    )

    app.add_middleware(TransferCounter)

    app.add_exception_handler(ServerBusyError, _server_busy)
    app.include_router(api_router, prefix="/api")
    # WebSocket for live notifications (top-level path, matching the Vite dev proxy for /ws).
    app.include_router(ws_routes.router)

    _mount_web_app(app)
    return app


def _mount_web_app(app: FastAPI) -> None:
    """Serve the built SPA with history-mode fallback, if a build is present."""
    dist = _web_dist_dir()
    if dist is None:
        logger.info("No web build found — API-only mode (Vite dev server serves the UI)")
        return

    logger.info("Serving web UI from %s", dist)
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    index_file = dist / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        # Unknown API/WebSocket paths must 404 (as JSON-ish), not fall through to index.html.
        if full_path == "api" or full_path.startswith("api/") or full_path == "ws":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        # Serve a real static asset if it exists; otherwise the SPA entry (history routing).
        candidate = (dist / full_path).resolve()
        if candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)
        # Always re-check the entry page: after an update, a cached copy would ask for script files
        # that no longer exist and show a blank screen.
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})
