"""Dev helper: remove the local SQLite database so migrations start fresh.

Run through ``just db-wipe``. This is a development tool, not an ``operad``
command, so it is not shipped with the application.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from operad_studio.api.config import get_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes", action="store_true", help="do not ask for confirmation"
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if not settings.is_sqlite:
        print("db-wipe only supports SQLite databases", file=sys.stderr)
        return 1
    raw = settings.database_url.removeprefix("sqlite:///")
    if not raw or raw == ":memory:" or raw.startswith("file:"):
        print("db-wipe needs a file-backed SQLite database", file=sys.stderr)
        return 1

    path = Path(raw).expanduser().resolve()
    targets = [path, Path(f"{path}-wal"), Path(f"{path}-shm")]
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
