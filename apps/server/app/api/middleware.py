"""Custom ASGI middleware."""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Content-Security-Policy tuned for the Vite-built SPA served by FastAPI in production:
# scripts are same-origin module bundles (no inline JS), styles allow inline (Framer Motion /
# color inputs), and preview needs blob:/data: images & media. In dev the UI is served by Vite,
# not FastAPI, so this does not interfere with HMR.
_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "media-src 'self' blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)

_SECURITY_HEADERS = {
    # Block MIME sniffing, framing (clickjacking), and cross-origin leaks.
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "X-Permitted-Cross-Domain-Policies": "none",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Content-Security-Policy": _CSP,
}


class SecurityHeadersMiddleware:
    """Adds hardening headers to every response.

    Written as plain ASGI rather than ``BaseHTTPMiddleware``: the latter relays every body chunk
    through an in-memory queue, which costs real throughput on multi-gigabyte transfers.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for header, value in _SECURITY_HEADERS.items():
                    headers.setdefault(header, value)
            await send(message)

        await self.app(scope, receive, send_with_headers)
