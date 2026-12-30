"""Top-level API router. Feature routers are mounted here under ``/api``."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import (
    access,
    auth,
    backups,
    devices,
    drives,
    files,
    health,
    logs,
    mirror,
    monitoring,
    network,
    roles,
    shares,
    storage,
    trash,
    uploads,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(devices.router)
api_router.include_router(files.router)
api_router.include_router(drives.router)
api_router.include_router(access.router)
api_router.include_router(uploads.router)
api_router.include_router(trash.router)
api_router.include_router(network.router)
api_router.include_router(logs.router)
api_router.include_router(monitoring.router)
api_router.include_router(backups.router)
api_router.include_router(mirror.router)
api_router.include_router(storage.router)
api_router.include_router(shares.router)

# Future feature routers (sharing, comments, notifications, ...) mount here.
