"""File SQLite connections for developer database tools."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def sqlite_file(database_url: str) -> Path:
    """Resolve a configured SQLite URL to a plain filesystem path."""
    try:
        url = make_url(database_url)
    except ArgumentError as exc:
        raise ValueError("requires a valid SQLite database URL") from exc
    if (
        url.get_backend_name() != "sqlite"
        or not url.database
        or url.database == ":memory:"
        or url.database.startswith("file:")
        or url.query
    ):
        raise ValueError("requires a file-backed SQLite URL without URI options")
    return Path(url.database).resolve()


def connect_read_only(path: Path) -> sqlite3.Connection:
    """Connect without creating the database or opening it for writes."""
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
