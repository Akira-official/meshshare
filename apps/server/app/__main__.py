"""Entry point for running the server directly (``uv run meshshare-server``) and for the
frozen PyInstaller executable that ships inside the desktop installer."""

from __future__ import annotations

import os
import threading
import time

import psutil
import uvicorn

from app.core.config import get_settings
from app.core.logging import configure_logging


def main() -> None:
    configure_logging()
    settings = get_settings()
    # Build the app instance and hand it to uvicorn directly. Passing the object (rather than
    # a "module:factory" import string) is the reliable path inside a frozen PyInstaller bundle,
    # where re-importing by string can fail. Single process, so no factory/reload is needed.
    from app.main import create_app

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host=settings.host,
            port=settings.port,
            log_config=None,  # use our logging configuration
            access_log=True,
            # Nothing sits in front of us, so forwarded headers are never trustworthy.
            proxy_headers=False,
            timeout_keep_alive=30,
        )
    )
    if parent := os.environ.get("MESHSHARE_PARENT_PID", ""):
        _exit_with_parent(server, int(parent))
    server.run()


def _exit_with_parent(server: uvicorn.Server, parent_pid: int) -> None:
    """Stop when the desktop app is gone.

    If the desktop app crashes or is killed from Task Manager, Windows leaves its children
    running. An orphan would keep port 8765, pushing the next launch onto a different port and
    breaking everybody's saved address.
    """
    try:
        parent = psutil.Process(parent_pid)
    except psutil.NoSuchProcess:
        return

    def watch() -> None:
        while parent.is_running():  # also false if the PID was reused by another program
            time.sleep(2)
        server.should_exit = True
        time.sleep(5)
        os._exit(0)  # a long transfer must not keep the orphan alive

    threading.Thread(target=watch, name="parent-watch", daemon=True).start()


if __name__ == "__main__":
    main()
