"""Start an explicit clean reinstall with a fresh local database."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from uuid import uuid4

from operad_studio.backup import backup_data, managed_data_dirs
from operad_studio.cli.update import release_app_lock
from operad_studio.migrations.runner import (
    RESET_STAGING_DIR,
    MigrationError,
    check_pending_reset,
    migrate,
)
from operad_studio.paths import get_paths


def migrate_with_reset(*, backup: bool = False) -> None:
    paths = get_paths()
    selected_home = os.environ.get("OPERAD_STUDIO_HOME", "").strip()
    configured_home = Path(selected_home).expanduser()
    if (
        not selected_home
        or paths.home in {Path(paths.home.anchor), Path.home().resolve()}
        or configured_home.is_symlink()
        or configured_home.is_junction()
    ):
        raise MigrationError("Reset requires an explicit, non-linked Operad Studio app home.")

    targets = managed_data_dirs(paths)
    kept = (paths.config, paths.logs, paths.cache, paths.tools, paths.home / "app")
    if any(path.resolve().is_relative_to(target) for path in kept for target in targets):
        raise MigrationError("Retained app directories cannot be inside the data being reset.")

    (paths.home / "app").mkdir(parents=True, exist_ok=True)
    with release_app_lock(paths.home):
        check_pending_reset(paths.home)
        if backup:
            print(f"Data backup saved to {backup_data(paths)}", file=sys.stderr)
        print(
            f"Resetting local projects, data, models and outputs in {paths.home}.",
            file=sys.stderr,
        )
        _reset_and_migrate(paths.home, targets)


def _reset_and_migrate(home: Path, targets: tuple[Path, ...]) -> None:
    staging = home / RESET_STAGING_DIR
    discarded = home / f".reset-data-discard-{uuid4().hex}"
    staging.mkdir(mode=0o700)
    prepared: list[Path] = []
    try:
        for target in targets:
            if target.exists():
                target.rename(staging / target.name)
            prepared.append(target)
        migrate(reset_in_progress=True)
        staging.rename(discarded)
    except BaseException:
        try:
            for target in reversed(prepared):
                if target.exists():
                    shutil.rmtree(target)
                original = staging / target.name
                if original.exists():
                    original.rename(target)
            staging.rmdir()
        except OSError as exc:
            raise MigrationError(
                f"Could not restore all local data after the failed reset. "
                f"Remaining original files are in {staging}: {exc}"
            ) from exc
        raise

    try:
        shutil.rmtree(discarded)
    except OSError as exc:
        print(f"operad: Could not fully remove old data at {discarded}: {exc}", file=sys.stderr)
