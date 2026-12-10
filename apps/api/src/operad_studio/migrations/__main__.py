"""Apply database migrations with ``python -m operad_studio.migrations``.

This is an internal hook used by the installers and dev tooling, not an
``operad`` command. End users never need to run it: setup and start apply
migrations automatically.
"""

import argparse
import sys

from operad_studio.backup import BackupError
from operad_studio.migrations.recovery import migrate_with_reset
from operad_studio.migrations.runner import IncompatibleDatabaseError, MigrationError, migrate
from operad_studio.releases import ReleaseError

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset-data", action="store_true")
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args()
    if args.backup and not args.reset_data:
        parser.error("--backup requires --reset-data")
    try:
        if args.reset_data:
            migrate_with_reset(backup=args.backup)
        else:
            migrate()
    except (BackupError, MigrationError, ReleaseError) as exc:
        message = f"operad: {exc}"
        if not args.reset_data and isinstance(exc, IncompatibleDatabaseError):
            message += (
                "\nFor a clean reinstall, rerun the installer with --reset (Linux/macOS) or "
                "-Reset (Windows). This deletes local projects, data, models and outputs."
            )
            print(message, file=sys.stderr)
            # Both installers use this status to offer recovery only for an incompatible schema.
            raise SystemExit(3) from None
        raise SystemExit(message) from None
