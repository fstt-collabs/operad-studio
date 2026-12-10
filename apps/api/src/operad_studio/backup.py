"""Archive the local database and files before an install or update."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from operad_studio.api.config import get_settings
from operad_studio.paths import AppPaths


class BackupError(RuntimeError):
    """Local data cannot be safely archived."""


def managed_data_dirs(paths: AppPaths) -> tuple[Path, ...]:
    targets = (paths.data, paths.projects, paths.models, paths.outputs)
    expected = tuple(paths.home / name for name in ("data", "projects", "models", "outputs"))
    if (
        targets != expected
        or any(target.resolve() != target for target in targets)
        or paths.db_file.resolve() != paths.db_file
        or get_settings().database_url != paths.database_url
    ):
        raise BackupError(
            "This operation requires the default data directories and database inside the app home."
        )
    return targets


def backup_data(paths: AppPaths) -> Path:
    """Write an SQLite-consistent ZIP, publishing it only after it is complete."""
    targets = managed_data_dirs(paths)
    directory = paths.home / "backups"
    if directory.resolve() != directory:
        raise BackupError("The backup directory must be a local directory in the app home.")

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    filename = directory / f"operad-studio-{timestamp}-{uuid4().hex[:8]}.bak.zip"
    try:
        directory.mkdir(mode=0o700, exist_ok=True)
        with TemporaryDirectory(dir=directory) as temporary:
            staging = Path(temporary)
            archive_path = staging / filename.name
            with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
                if paths.db_file.is_file():
                    snapshot = staging / "app.db"
                    source_uri = paths.db_file.as_uri() + "?mode=ro"
                    with (
                        closing(sqlite3.connect(source_uri, uri=True)) as source,
                        closing(sqlite3.connect(snapshot)) as copy,
                    ):
                        source.backup(copy)
                    archive.write(snapshot, "data/app.db")
                _add_files(archive, paths, targets)
            archive_path.rename(filename)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"Could not create the data backup: {exc}") from exc
    return filename


def _add_files(archive: ZipFile, paths: AppPaths, targets: tuple[Path, ...]) -> None:
    database_files = {
        paths.db_file.with_name("app.db" + suffix) for suffix in ("", "-wal", "-shm", "-journal")
    }

    def raise_walk_error(error: OSError) -> None:
        raise error

    for target in targets:
        if not target.exists():
            continue
        for root, directories, files in target.walk(on_error=raise_walk_error):
            archive.write(root, root.relative_to(paths.home))
            for name in directories:
                path = root / name
                if path.is_junction() or path.is_symlink():
                    raise BackupError(f"Cannot back up linked data: {path}")
            for name in files:
                path = root / name
                if path.is_symlink() or not path.is_file():
                    raise BackupError(f"Cannot back up a linked or non-regular file: {path}")
                if path not in database_files:
                    archive.write(path, path.relative_to(paths.home))
