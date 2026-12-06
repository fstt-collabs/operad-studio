"""Dev helper: remove the local SQLite database so migrations start fresh.

Run through ``just db-wipe``. This is a development tool, not an ``operad``
command, so it is not shipped with the application.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from operad_studio.api.config import get_settings
from operad_studio.paths import find_repo_root, get_paths
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes", action="store_true", help="do not ask for confirmation"
    )
    args = parser.parse_args(argv)

    root = find_repo_root()
    if root is None:
        print("db-wipe requires a source checkout", file=sys.stderr)
        return 1

    dev_home = root / ".operad-dev"
    path = dev_home / "data" / "app.db"
    try:
        url = make_url(get_settings().database_url)
    except ArgumentError:
        print("db-wipe requires a valid SQLite database URL", file=sys.stderr)
        return 1
    targets = [path, Path(f"{path}-wal"), Path(f"{path}-shm"), Path(f"{path}-journal")]
    if (
        get_paths().home != dev_home
        or url.get_backend_name() != "sqlite"
        or url.query
        or not url.database
        or Path(url.database).expanduser().resolve() != path
        or any(target.resolve() != target for target in targets)
    ):
        print(
            f"db-wipe requires an isolated development home at {dev_home} "
            "with its default database path",
            file=sys.stderr,
        )
        return 1

    existing = [target for target in targets if target.is_file()]
    if not existing:
        print(f"no database to wipe at {path}")
        return 0

    print("Would remove:")
    for target in existing:
        print(f"  {target}")
    print("(artifacts and other data are kept)")
    if not args.yes:
        try:
            reply = input("Remove these files? [y/N] ")
        except EOFError:
            print("not a terminal; pass --yes to confirm", file=sys.stderr)
            return 1
        if reply.strip().lower() not in {"y", "yes"}:
            print("aborted", file=sys.stderr)
            return 1

    for target in existing:
        target.unlink()
    print("database wiped; run `just db-migrate` to recreate it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
