"""Housekeeping for artifact files left behind by interrupted runs."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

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


def clean_artifact_rows(root: Path, session_factory: Callable[[], Session]) -> int:
    """Drop metadata rows whose artifact files no longer exist.

    A killed process can leave a row committed after only some of its files
    were written. Files are cleaned by :func:`clean_orphans`; this removes the
    rows that would otherwise point at nothing.
    """
    from sqlalchemy import select

    from operad_studio.api.models import ArtifactMetadataRecord

    objects = root / "objects"
    metadata = root / "metadata"
    removed = 0
    with session_factory() as session:
        for row in session.scalars(select(ArtifactMetadataRecord)).all():
            if not (objects / row.id).is_file() or not (metadata / f"{row.id}.json").is_file():
                session.delete(row)
                removed += 1
        session.commit()
    return removed
