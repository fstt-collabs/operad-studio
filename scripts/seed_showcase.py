"""Seed a disposable development copy of Operad Studio."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from operad_studio.paths import find_repo_root

from scripts.showcase.home import ShowcaseError, configure_showcase, showcase_home


def _seed() -> None:
    # Import the app services only after picking the isolated home and database.
    from operad_studio.migrations.runner import migrate
    from operad_studio.runs.pipeline_process import limit_native_threads

    limit_native_threads()
    migrate()

    from scripts.showcase.seed import seed

    seed()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, help="Empty or previously seeded app home")
    args = parser.parse_args(argv)
    root = find_repo_root()
    if root is None:
        parser.error("Run this command from an Operad Studio source checkout")
    target = args.home if args.home is not None else root / ".operad-showcase"
    try:
        with showcase_home(target) as home:
            configure_showcase(home)
            print(f"Showcase home: {home}", flush=True)
            _seed()
    except (ShowcaseError, OSError) as error:
        print(f"seed-showcase: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
