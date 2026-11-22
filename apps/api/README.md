# API

FastAPI + SQLAlchemy + Alembic + SQLite. The package also contains the `operad` CLI, the migrations, and the built web UI in release wheels.

From the repository root:

```bash
just setup      # uv sync, npm ci, migrate
just dev        # Vite + uvicorn with reload
just check
just test
```

For direct API work inside `apps/api`:

```bash
uv sync
uv run python -m operad_studio.migrations
uv run uvicorn operad_studio.api.main:app --reload
```

Settings live in `src/operad_studio/api/config.py`; the platform data layout lives in `src/operad_studio/paths.py` and can be inspected with `operad paths`.
