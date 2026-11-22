# Database tooling

The API uses one SQLite database at `<home>/data/app.db`. `operad paths` shows where the app home is; `DATABASE_URL` overrides the database location.

## Applying migrations

Migrations are applied automatically by `just setup`, `just dev`, and `operad start`. To apply them explicitly:

```bash
just setup       # dependencies and migrations
just db-migrate  # migrations only
```

`db-migrate` is a dev task, not an `operad` command; installers apply migrations through the private `python -m operad_studio.migrations` hook. In the container, use `just setup-docker` or `docker compose run --rm dev uv run --project apps/api python scripts/dev.py migrate`.

## Wiping the database

`db-wipe` is a development-only task, not an `operad` command. Stop the app first, then remove the database and re-create it from migrations:

```bash
just db-wipe                # confirms before deleting
just db-wipe -- --yes       # skips the confirmation
just db-migrate
```

It calls `scripts/db_wipe.py`, deletes `app.db` and its `-wal`/`-shm` files, and only works with a file-backed SQLite database. It does not touch artifacts (`<home>/data/artifacts`), projects, models, outputs, or logs; remove those directories yourself for a full reset. To find them, run `operad paths`.

Tests use the throwaway home and database set up in `apps/api/tests/conftest.py`, never the developer's real data.

## Out of scope

The empty `0001_initial` revision is intentional. Tables for runs, block runs, events, and artifact metadata are issue #11; event/log content is #12 and background execution is #13.
