"""Create a consistent SQLite database backup in the chosen directory."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkdtemp

from operad_studio.api.config import get_settings
from operad_studio.migrations.sqlite_files import connect_read_only, sqlite_file


def copy_database(source: Path, destination: Path) -> Path:
    with closing(connect_read_only(source)) as database:
        destination.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        folder = Path(mkdtemp(prefix=f"{source.stem}-{timestamp}-", dir=destination))
        partial = folder / f".{source.name}.partial"
        backup = folder / source.name
        try:
            with closing(sqlite3.connect(partial)) as copy:
                database.backup(copy)
            partial.replace(backup)
        except BaseException:
            shutil.rmtree(folder)
            raise
    return backup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="directory in which to save the snapshot"
    )
    args = parser.parse_args(argv)

    try:
        source = sqlite_file(get_settings().database_url)
        if not source.is_file():
            print(f"db-backup: no database file at {source}", file=sys.stderr)
            return 1
        backup = copy_database(source, args.directory.expanduser().resolve())
    except (sqlite3.Error, OSError, ValueError) as exc:
        print(f"db-backup: {exc}", file=sys.stderr)
        return 1

    print(f"Database backup: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
