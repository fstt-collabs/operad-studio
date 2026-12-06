"""Claim a disposable app home before any store or migration can open it."""

from __future__ import annotations

import os
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

_MARKER = ".operad-showcase-owner"
_SIGNATURE = b"Operad Studio development showcase v1\n"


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
    if marker.is_symlink() or not marker.is_file() or marker.read_bytes() != _SIGNATURE:
        raise ShowcaseError(f"Use an empty showcase directory or an existing showcase home: {home}")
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
                raise ShowcaseError(f"Showcase files must stay within the showcase home: {child}")
        for name in files:
            child = directory / name
            if child.stat().st_nlink > 1:
                raise ShowcaseError(f"Showcase files must not be hard links: {child}")


@contextmanager
def showcase_home(target: Path) -> Iterator[Path]:
    """Reserve a showcase home while it is being seeded."""
    absolute = Path(os.path.abspath(target.expanduser()))
    if absolute.resolve() != absolute:
        raise ShowcaseError(f"Showcase directory must not use a symbolic link: {absolute}")
    marker = _claim(absolute)
    with marker.open("r+b") as handle:
        _lock(handle)
        _check_contents(absolute)
        yield absolute
