"""Claim a disposable app home before any store or migration can open it."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from operad_studio.paths import get_paths, load_env_files
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

_MARKER = ".operad-showcase-owner"
_SIGNATURE = b"Operad Studio development showcase v1\n"
_APP_DIRECTORIES = (
    "data",
    "projects",
    "models",
    "outputs",
    "cache",
    "logs",
    "config",
    "tools",
)


class ShowcaseError(RuntimeError):
    """An error the seed command can report without a traceback."""


def _claim(home: Path) -> Path:
    home.mkdir(parents=True, exist_ok=True)
    marker = home / _MARKER
    if not marker.exists() and not any(home.iterdir()):
        try:
            with marker.open("xb") as handle:
                handle.write(_SIGNATURE)
        except FileExistsError:
            pass  # Another invocation is claiming the same home.
    if marker.is_symlink() or not marker.is_file():
        raise ShowcaseError(
            f"Use an empty showcase directory or an existing showcase home: {home}"
        )
    return marker


def _lock(handle: BinaryIO) -> None:
    """Acquire a process lock released automatically when the file closes."""
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        raise ShowcaseError("This showcase home is already in use") from error


def _check_contents(home: Path) -> None:
    for directory, subdirs, files in home.walk():
        for name in (*subdirs, *files):
            child = directory / name
            if child.is_symlink() or child.is_junction():
                raise ShowcaseError(
                    f"Showcase files must stay within the showcase home: {child}"
                )
        for name in files:
            child = directory / name
            if child.stat().st_nlink > 1:
                raise ShowcaseError(f"Showcase files must not be hard links: {child}")


@contextmanager
def showcase_home(target: Path) -> Iterator[Path]:
    """Reserve a showcase home while it is being seeded."""
    absolute = Path(os.path.abspath(target.expanduser()))
    load_env_files()
    configured_home = get_paths().home.resolve()
    if absolute.is_relative_to(configured_home) and (
        absolute != configured_home or not (absolute / _MARKER).is_file()
    ):
        raise ShowcaseError(
            f"Choose a separate showcase directory outside your app home: {absolute}"
        )
    if absolute.resolve() != absolute:
        raise ShowcaseError(
            f"Showcase directory must not use a symbolic link: {absolute}"
        )
    marker = _claim(absolute)
    with marker.open("r+b") as handle:
        _lock(handle)
        if handle.read() != _SIGNATURE:
            raise ShowcaseError(f"Showcase ownership marker is invalid: {marker}")
        _check_contents(absolute)
        yield absolute


def configure_showcase(home: Path) -> None:
    """Point the seed process and subsequent dev server at the same local data."""
    overrides = {
        f"OPERAD_STUDIO_{name.upper()}_DIR": str(home / name)
        for name in _APP_DIRECTORIES
    }
    overrides.update(OPERAD_STUDIO_HOME=str(home), APP_ENV="development")
    controlled = {*overrides, "DATABASE_URL"}
    for key in tuple(os.environ):
        if key.upper() in controlled:
            del os.environ[key]
    os.environ.update(overrides)
    paths = get_paths()
    message = (
        f"Cannot represent the showcase database path in a SQLite URL: {paths.db_file}"
    )
    try:
        database = make_url(paths.database_url)
    except ArgumentError as error:
        raise ShowcaseError(message) from error
    if database.query or database.database != paths.db_file.as_posix():
        raise ShowcaseError(message)
    os.environ["DATABASE_URL"] = paths.database_url
