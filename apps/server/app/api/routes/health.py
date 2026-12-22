"""Health & system endpoints.

``/health`` is a cheap liveness probe used by the Electron desktop shell to know when the
backend has finished booting before it shows the window. ``/system`` returns live host
metrics for the admin dashboard (CPU / RAM / disk).
"""

from __future__ import annotations

import time

from fastapi import APIRouter
from pydantic import BaseModel

from app import __version__

router = APIRouter(tags=["system"])

_STARTED_AT = time.monotonic()


class HealthResponse(BaseModel):
    status: str
    version: str
    uptime_seconds: float


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Cheap, unauthenticated liveness probe (used by the desktop shell to await boot)."""
    return HealthResponse(
        status="ok",
        version=__version__,
        uptime_seconds=round(time.monotonic() - _STARTED_AT, 3),
    )
