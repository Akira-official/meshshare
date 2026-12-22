"""Logging configuration.

Logs are written both to the console (for the desktop app to surface) and to a rotating
file inside the data directory, satisfying the "nothing should be lost" requirement for
server/runtime logs. Structured audit/activity logs are stored separately in the database.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.core.paths import get_data_paths

_CONFIGURED = False

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root logging once. Idempotent."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    console = logging.StreamHandler()
    console.setFormatter(formatter)

    log_file = get_data_paths().logs_dir / "server.log"
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()
    root.addHandler(console)
    root.addHandler(file_handler)

    # Uvicorn access logs are noisy; let them propagate through our handlers instead.
    for noisy in ("uvicorn.access",):
        logging.getLogger(noisy).handlers.clear()

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
