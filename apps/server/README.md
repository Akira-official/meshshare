# @meshshare/server

Mesh Share backend — FastAPI REST API, WebSockets, SQLAlchemy, native file storage.

Everything is **local-first**. No cloud, no external services. SQLite by default;
PostgreSQL optional. All data (users, roles, files, versions, logs, config) lives on
the host machine under the Mesh Share data directory.

## Develop

```bash
uv sync                    # create .venv and install deps
uv run meshshare-server    # start the API (http://127.0.0.1:8765)
```

Or with autoreload for development:

```bash
uv run uvicorn app.main:create_app --factory --reload --port 8765
```

## Data directory

Resolved at runtime (override with `MESHSHARE_DATA_DIR`):

- **Windows (packaged):** `%PROGRAMDATA%\MeshShare`
- **Dev:** `<repo>/data`

Contains: `meshshare.db`, `storage/`, `logs/`, `backups/`, `config.json`.

## Packaging

The server is frozen into a single executable with PyInstaller and shipped inside the
Electron installer, so end users never install Python:

```bash
uv run pyinstaller packaging/meshshare-server.spec
```
