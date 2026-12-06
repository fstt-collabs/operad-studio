"""Claim a disposable app home before any store or migration can open it."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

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


@contextmanager
def showcase_home(target: Path):
    """Reserve a showcase home while it is being seeded."""
    absolute = Path(os.path.abspath(target.expanduser()))
    if absolute.resolve() != absolute:
        raise ShowcaseError(f"Showcase directory must not use a symbolic link: {absolute}")
    _claim(absolute)
    yield absolute
