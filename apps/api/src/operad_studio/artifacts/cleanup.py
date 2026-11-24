"""Housekeeping for artifact files left behind by interrupted runs."""

from __future__ import annotations

import shutil
from pathlib import Path

STAGING_DIR = "handoff"
"""Directory under the artifact root holding in-flight process handoffs."""


def clean_staging(root: Path) -> int:
    """Remove every staged handoff directory from a previous process.

    Called at startup, when no run can still be reading staged files. A run
    normally removes its own staging directory when it finishes; this sweep is
    for runs that were killed before they could do that.
    """
    staging = root / STAGING_DIR
    if not staging.is_dir():
        return 0
    removed = 0
    for entry in staging.iterdir():
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            entry.unlink(missing_ok=True)
        removed += 1
    if not any(staging.iterdir()):
        staging.rmdir()
    return removed


def clean_orphans(root: Path) -> int:
    """Drop files whose counterpart is missing after a partial write.

    ``ArtifactStore.write`` unlinks both files when a write fails normally, but
    a killed process cannot run that cleanup. An object without metadata is
    unusable, and metadata without an object points at bytes that no longer
    exist.
    """
    objects = root / "objects"
    metadata = root / "metadata"
    removed = 0
    if objects.is_dir():
        for path in objects.iterdir():
            if not (metadata / f"{path.name}.json").is_file():
                path.unlink(missing_ok=True)
                removed += 1
    if metadata.is_dir():
        for path in metadata.glob("*.json"):
            if not (objects / path.stem).is_file():
                path.unlink(missing_ok=True)
                removed += 1
    return removed
