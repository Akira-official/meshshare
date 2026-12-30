"""How stored files are sent to browsers: fast, resumable, and safe to preview."""

from __future__ import annotations

from pathlib import Path

import anyio
from fastapi import Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.types import Send

# Types a browser would *execute* in our origin. Uploaded content is untrusted, so previews of
# these are shown as source text; anything can still be downloaded as-is.
_ACTIVE_TYPES = {
    "text/html",
    "application/xhtml+xml",
    "text/javascript",
    "application/javascript",
    "application/x-javascript",
    "text/xml",
    "application/xml",
}

_SVG_SANDBOX = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"


class StreamingFileResponse(FileResponse):
    """Starlette reads 64 KiB per hop to the thread pool; 1 MiB means far fewer round trips."""

    chunk_size = 1024 * 1024

    async def _handle_simple(self, send: Send, send_header_only: bool, send_pathsend: bool) -> None:
        """Send exactly the length announced, even if the file is growing (a recording, a log)."""
        size = int(self.headers["content-length"])
        if send_header_only or size == 0:
            await super()._handle_simple(send, True, send_pathsend)
            return
        await send(
            {"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers}
        )
        async with await anyio.open_file(self.path, mode="rb") as file:
            while size > 0:
                chunk = await file.read(min(self.chunk_size, size))
                if not chunk:
                    raise RuntimeError("File shrank while it was being sent")
                size -= len(chunk)
                await send({"type": "http.response.body", "body": chunk, "more_body": size > 0})


def file_response(
    path: Path,
    *,
    name: str,
    mime_type: str,
    inline: bool = False,
    background: BackgroundTask | None = None,
) -> FileResponse:
    """Build a download/preview response.

    The filename goes through Starlette's encoder (RFC 5987 ``filename*``), so names in Hindi or
    with dashes and quotes work — header values themselves may only contain Latin-1.
    """
    headers: dict[str, str] = {}
    if inline:
        base_type = mime_type.split(";", 1)[0].strip().lower()
        if base_type in _ACTIVE_TYPES:
            mime_type = "text/plain"
        elif base_type == "image/svg+xml":
            headers["Content-Security-Policy"] = _SVG_SANDBOX
    return StreamingFileResponse(
        path,
        media_type=mime_type,
        filename=name,
        content_disposition_type="inline" if inline else "attachment",
        headers=headers,
        background=background,
    )


def is_new_transfer(request: Request) -> bool:
    """False for follow-up range requests (video seeking, resumed downloads).

    One viewing of a video is dozens of range requests; logging each would bury the audit trail.
    """
    byte_range = request.headers.get("range")
    return byte_range is None or byte_range.replace(" ", "").startswith("bytes=0-")
