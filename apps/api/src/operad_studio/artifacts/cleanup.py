"""Housekeeping for artifacts left behind by interrupted runs."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select

from operad_studio.api.models import ArtifactMetadataRecord

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


def clean_orphans(root: Path) -> int:
    """Drop files whose counterpart is missing after a partial write.

    ``ArtifactStore.write`` unlinks both files when a write fails normally, but
    a killed process cannot run that cleanup. An object without metadata is
    unusable, and metadata without an object points at bytes that no longer
    exist. Called at startup, when no run can still be writing.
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

    Files are cleaned by :func:`clean_orphans`; this removes the rows that would
    otherwise point at nothing. Called at startup with the global file sweep.
    """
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


def clean_run_artifacts(root: Path, session_factory: Callable[[], Session], run_id: str) -> int:
    """Drop one cancelled run's metadata whose bytes never made it to disk.

    Scope matters here: other runs may be writing while this runs, so only this
    run's entries are touched. Orphan object files carry no run id and are
    swept by :func:`clean_orphans` at the next startup instead.
    """
    objects = root / "objects"
    metadata = root / "metadata"
    removed: set[str] = set()
    if metadata.is_dir():
        for path in metadata.glob("*.json"):
            try:
                info = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if info.get("run") != run_id:
                continue
            if not (objects / path.stem).is_file():
                path.unlink(missing_ok=True)
                removed.add(path.stem)
    with session_factory() as session:
        rows = session.scalars(
            select(ArtifactMetadataRecord).where(ArtifactMetadataRecord.run_id == run_id)
        ).all()
        for row in rows:
            if not (objects / row.id).is_file() or not (metadata / f"{row.id}.json").is_file():
                session.delete(row)
                removed.add(row.id)
        session.commit()
    return len(removed)
