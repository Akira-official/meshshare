"""Database bootstrap run at startup.

For development and the desktop app's first launch this creates the schema directly from
the models and seeds defaults, so the app is immediately usable. Production deployments that
prefer migration-managed schema evolution run Alembic (``alembic upgrade head``); the two are
kept consistent because both derive from the same ``Base.metadata``.

``create_all`` only creates *missing tables* — it never alters an existing one. So when a new
version adds columns to a table that already exists (e.g. an app that auto-updated), we apply
small additive ``ALTER TABLE ... ADD COLUMN`` migrations here, guarded to run only when needed.
"""

from __future__ import annotations

from sqlalchemy import inspect

import app.models  # noqa: F401 - registers all models on Base.metadata
from app.core.database import Base, SessionLocal, engine
from app.core.logging import get_logger
from app.db.seed import seed_owner, seed_roles
from app.services import trash_service

logger = get_logger(__name__)

# Columns that were added to existing tables in later versions. Kept additive & nullable so
# they can be applied in-place to a database from an older release.
_ADDITIVE_COLUMNS: dict[str, dict[str, str]] = {
    "users": {
        "totp_secret": "VARCHAR(64)",
        "totp_enabled": "BOOLEAN NOT NULL DEFAULT 0",
        "totp_recovery_codes": "JSON",
    },
    "folders": {
        "original_name": "VARCHAR(255)",
        "is_restricted": "BOOLEAN NOT NULL DEFAULT 0",
        "external_path": "VARCHAR(1024)",
    },
    "files": {"original_name": "VARCHAR(255)"},
}


def _apply_additive_migrations() -> None:
    """Add any columns present in the models but missing from an existing table."""
    if not engine.url.get_backend_name().startswith("sqlite"):
        return  # Postgres deployments manage schema with Alembic.

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _ADDITIVE_COLUMNS.items():
            if table not in existing_tables:
                continue  # brand-new install — create_all already made it with all columns
            present = {col["name"] for col in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in present:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                    logger.info("Migrated: added %s.%s", table, name)


def init_database() -> None:
    Base.metadata.create_all(bind=engine)
    _apply_additive_migrations()
    with SessionLocal() as db:
        trash_service.release_legacy_names(db)
        roles = seed_roles(db)
        seed_owner(db, roles)
        db.commit()
    logger.info("Database ready (schema ensured, defaults seeded)")
