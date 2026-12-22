# Migrations

The app bootstraps its schema from the models on first run (`create_all`), so development is
zero-setup. For production, generate the initial migration once (after `uv sync`) and manage
schema changes with Alembic thereafter:

```bash
uv run alembic revision --autogenerate -m "initial schema"
uv run alembic upgrade head
```

`app/migrations/env.py` reads the database URL from application settings and targets
`Base.metadata`, so autogeneration always reflects the current models.
