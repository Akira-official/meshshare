"""Resolution of the Mesh Share data directory and its sub-paths.

All persistent state lives under a single data directory so the whole system can be
backed up or moved by copying one folder. The location is resolved once at startup:

1. ``MESHSHARE_DATA_DIR`` environment variable, if set (used by the packaged desktop app).
2. ``%PROGRAMDATA%\\MeshShare`` on Windows.
3. ``<repo>/data`` in development / other platforms.
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path


def _default_data_dir() -> Path:
    override = os.environ.get("MESHSHARE_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()

    if sys.platform == "win32":
        program_data = os.environ.get("PROGRAMDATA")
        if program_data:
            return Path(program_data) / "MeshShare"

    # Development fallback: <repo>/data (four levels up from this file:
    # app/core/paths.py -> app -> server -> apps -> repo)
    return Path(__file__).resolve().parents[4] / "data"


class DataPaths:
    """Typed accessor for the directories that make up the Mesh Share data store."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def database_file(self) -> Path:
        return self.root / "meshshare.db"

    @property
    def storage_dir(self) -> Path:
        """Root of the native file storage tree (actual user file blobs)."""
        return self.root / "storage"

    @property
    def versions_dir(self) -> Path:
        """Immutable prior versions of files."""
        return self.root / "versions"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def backups_dir(self) -> Path:
        return self.root / "backups"

    @property
    def tmp_dir(self) -> Path:
        """Scratch space for in-progress uploads before they are committed."""
        return self.root / "tmp"

    @property
    def config_file(self) -> Path:
        return self.root / "config.json"

    def ensure(self) -> DataPaths:
        """Create all directories if they do not yet exist. Safe to call repeatedly."""
        for path in (
            self.root,
            self.storage_dir,
            self.versions_dir,
            self.logs_dir,
            self.backups_dir,
            self.tmp_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        return self


@lru_cache(maxsize=1)
def get_data_paths() -> DataPaths:
    """Return the process-wide :class:`DataPaths`, creating directories on first use."""
    return DataPaths(_default_data_dir()).ensure()
