"""Content-type-aware gzip.

Starlette's stock ``GZipMiddleware`` compresses *every* response above a size threshold. That
is actively harmful for a file server: it burns CPU trying to compress already-compressed media
(JPEG/MP4/ZIP/PDF), and it strips ``Content-Length``/``Accept-Ranges`` so browsers can no longer
seek within videos/audio or resume downloads. Both slow large transfers down.

This middleware compresses **only** genuinely compressible responses (HTML/CSS/JS/JSON/SVG/text)
— which is where gzip actually helps, e.g. the SPA bundle on first load — and streams everything
else through untouched, preserving range requests and avoiding wasted CPU.
"""

from __future__ import annotations

import gzip

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Only these content types are worth compressing. Everything else (file blobs, images, audio,
# video, archives, PDFs) streams through as-is.
_COMPRESSIBLE_EXACT = {
    "application/json",
    "application/javascript",
    "application/manifest+json",
    "application/xml",
    "application/xhtml+xml",
    "application/wasm",
    "image/svg+xml",
}


def _is_compressible(content_type: str) -> bool:
    ct = content_type.split(";", 1)[0].strip().lower()
    return ct.startswith("text/") or ct in _COMPRESSIBLE_EXACT


class CompressibleGZipMiddleware:
    """Gzip compressible text/JSON responses; pass binary/media responses through verbatim."""

    def __init__(self, app: ASGIApp, minimum_size: int = 1024) -> None:
        self.app = app
        self.minimum_size = minimum_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "gzip" not in Headers(scope=scope).get("accept-encoding", ""):
            await self.app(scope, receive, send)
            return
        await _GZipResponder(self.app, self.minimum_size)(scope, receive, send)


class _GZipResponder:
    """Buffer a response, then either gzip it (compressible + big enough) or pass it through.

    Non-compressible responses are streamed straight to the client chunk-by-chunk with their
    headers untouched, so file downloads keep ``Content-Length``/``Accept-Ranges``. Compressible
    responses (always small here — JSON/text/the JS bundle) are buffered whole so the correct
    ``Content-Length`` can be set for the gzip stream.
    """

    def __init__(self, app: ASGIApp, minimum_size: int) -> None:
        self.app = app
        self.minimum_size = minimum_size
        self.send: Send = _unattached_send
        self.start_message: Message | None = None
        self.compressible = False
        self.started = False  # whether we've already forwarded the (passthrough) start message
        self.body = bytearray()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.send = send
        await self.app(scope, receive, self._send)

    async def _send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.start_message = message
            headers = Headers(raw=message["headers"])
            self.compressible = (
                "content-encoding" not in headers
                # A user's file (even a text one) can be gigabytes: never buffer it in memory,
                # and keep its Content-Length / Range support intact.
                and "content-disposition" not in headers
                and _is_compressible(headers.get("content-type", ""))
            )
            return

        if message["type"] != "http.response.body":
            await self.send(message)
            return

        assert self.start_message is not None

        # Not compressible → stream through verbatim (forward the start once, then each chunk).
        if not self.compressible:
            if not self.started:
                await self.send(self.start_message)
                self.started = True
            await self.send(message)
            return

        # Compressible → accumulate the whole body, then decide at the end.
        self.body.extend(message.get("body", b""))
        if message.get("more_body", False):
            return
        await self._finish()

    async def _finish(self) -> None:
        assert self.start_message is not None
        original = bytes(self.body)
        headers = MutableHeaders(raw=self.start_message["headers"])

        if len(original) >= self.minimum_size:
            compressed = gzip.compress(original, compresslevel=6)
            if len(compressed) < len(original):
                headers["Content-Encoding"] = "gzip"
                headers["Content-Length"] = str(len(compressed))
                vary = headers.get("Vary")
                headers["Vary"] = f"{vary}, Accept-Encoding" if vary else "Accept-Encoding"
                await self.send(self.start_message)
                await self.send({"type": "http.response.body", "body": compressed})
                return

        # Too small or not worth it: send the original untouched.
        await self.send(self.start_message)
        await self.send({"type": "http.response.body", "body": original})


async def _unattached_send(_message: Message) -> None:  # pragma: no cover - safety stub
    raise RuntimeError("send not attached")
