"""Seed a disposable development copy of Operad Studio."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from operad_studio.migrations.runner import MigrationError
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


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, help="Empty or previously seeded app home")
    parser.add_argument(
        "--show-test-blocks", action="store_true", help="Expose the Test block catalog"
    )
    parser.add_argument(
        "--serve", action="store_true", help="Launch the seeded Vite and API servers"
    )
    parser.add_argument(
        "--api-port", type=_port, help="API port when serving (defaults to 8000)"
    )
    parser.add_argument(
        "--web-port", type=_port, help="Vite port when serving (defaults to 5173)"
    )
    parser.add_argument(
        "--host", help="Bind address when serving (defaults to 127.0.0.1)"
    )
    args = parser.parse_args(argv)
    if not args.serve and any((args.api_port, args.web_port, args.host)):
        parser.error("--api-port, --web-port and --host require --serve")
    root = find_repo_root()
    if root is None:
        parser.error("Run this command from an Operad Studio source checkout")
    target = args.home if args.home is not None else root / ".operad-showcase"
    try:
        with showcase_home(target) as home:
            configure_showcase(home)
            if args.show_test_blocks:
                os.environ["OPERAD_STUDIO_SHOW_TEST_BLOCKS"] = "true"
            print(f"Showcase home: {home}", flush=True)
            _seed()
            if args.serve:
                command = [sys.executable, "scripts/dev.py", "dev"]
                for flag, value in (
                    ("--api-port", args.api_port),
                    ("--web-port", args.web_port),
                    ("--host", args.host),
                ):
                    if value is not None:
                        command.extend((flag, str(value)))
                return subprocess.run(command, cwd=root, check=False).returncode
    except (MigrationError, ShowcaseError, OSError) as error:
        print(f"seed-showcase: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
