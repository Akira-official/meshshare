"""Counts file transfers in progress, so an app update can wait for a quiet moment."""

from __future__ import annotations

import time

from starlette.types import ASGIApp, Receive, Scope, Send

# Large uploads arrive as separate requests; a gap this short is still the same transfer.
_SETTLE_SECONDS = 10.0

_running = 0
_last_finished = float("-inf")


def is_transferring() -> bool:
    return _running > 0 or time.monotonic() - _last_finished < _SETTLE_SECONDS


def running() -> int:
    return _running


def _is_transfer(path: str) -> bool:
    return path.startswith("/api/") and (
        path.endswith(("/download", "/upload", "/upload-raw")) or path.startswith("/api/uploads")
    )


class TransferCounter:
    """Plain ASGI, so it adds nothing to each chunk of a transfer."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        global _running, _last_finished
        if scope["type"] != "http" or not _is_transfer(scope["path"]):
            await self.app(scope, receive, send)
            return
        _running += 1
        try:
            await self.app(scope, receive, send)
        finally:
            _running -= 1
            _last_finished = time.monotonic()
