"""Inspect the development SQLite database from the checkout."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from operad_studio.api.config import get_settings
from operad_studio.migrations.runner import inspect_migration, migration_config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, DBAPIError


def main() -> int:
    try:
        url = make_url(get_settings().database_url)
    except ArgumentError:
        print("db-status requires a valid SQLite database URL", file=sys.stderr)
        return 1

    if (
        url.get_backend_name() != "sqlite"
        or not url.database
        or url.database == ":memory:"
        or url.database.startswith("file:")
        or url.query
    ):
        print(
            "db-status requires a file-backed SQLite URL without URI options",
            file=sys.stderr,
        )
        return 1

    path = Path(url.database).resolve()
    print(f"Database: {path}")
    try:
        path.stat()
    except FileNotFoundError:
        print("Revision: none")
        print("Status: the next migration will create a fresh database.")
        return 0
    except OSError as exc:
        print(f"db-status could not inspect the database: {exc}", file=sys.stderr)
        return 1

    uri = f"{path.as_uri()}?mode=ro"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with engine.connect() as connection:
            # Read the revision and table metadata from the same SQLite snapshot.
            connection.exec_driver_sql("BEGIN")
            state = inspect_migration(
                connection,
                migration_config(connection),
                migration_config(connection, legacy=True),
                f'SQLite database "{path}"',
            )
    except DBAPIError as exc:
        print(f"db-status could not read the database: {exc.orig}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print(f"Revision: {', '.join(state.revisions) or 'none'}")
    print(f"Target: {', '.join(state.target_revisions)}")
    if state.error is not None:
        print(f"Status: migration blocked. {state.error}", file=sys.stderr)
        return 1
    if state.legacy:
        print("Status: the next migration will upgrade this legacy database in place.")
    elif not state.revisions:
        print("Status: the next migration will create the schema.")
    elif state.revisions == state.target_revisions:
        print("Status: the database is up to date.")
    else:
        print("Status: the next migration will apply pending revisions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
