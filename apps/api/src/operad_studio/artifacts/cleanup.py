"""Housekeeping for artifacts left behind by interrupted runs."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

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
            if not path.is_file():
                continue
            if not (metadata / f"{path.name}.json").is_file():
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    continue
                removed += 1
    if metadata.is_dir():
        for path in metadata.glob("*.json"):
            if not path.is_file():
                continue
            if not (objects / path.stem).is_file():
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    continue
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
        for row in session.scalars(
            select(ArtifactMetadataRecord).where(ArtifactMetadataRecord.pruned_at.is_(None))
        ):
            if not (objects / row.id).is_file() or not (metadata / f"{row.id}.json").is_file():
                session.delete(row)
                removed += 1
        session.commit()
    return removed


def discard_run_artifacts(root: Path, session_factory: Callable[[], Session], run_id: str) -> int:
    """Remove every artifact produced by one aborted run.

    Artifacts are run-scoped intermediates: they exist to feed the next block
    in the same run, and an aborted run will never be resumed or cached, so
    even a fully written artifact from it is dead weight. Exported copies in
    ``outputs/`` or a project are user files and are deliberately left alone.

    Only this run's ids are touched, so other runs can keep writing while this
    runs. Object files without metadata carry no run id and are swept by
    :func:`clean_orphans` at the next startup instead.
    """
    objects = root / "objects"
    metadata = root / "metadata"
    ids: set[str] = set()

    if metadata.is_dir():
        for path in metadata.glob("*.json"):
            try:
                info = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(info, dict) and info.get("run") == run_id:
                ids.add(path.stem)

    with session_factory() as session:
        where = ArtifactMetadataRecord.run_id == run_id
        ids.update(session.scalars(select(ArtifactMetadataRecord.id).where(where)).all())
        session.execute(delete(ArtifactMetadataRecord).where(where))
        session.commit()

    for artifact_id in ids:
        (objects / artifact_id).unlink(missing_ok=True)
        (metadata / f"{artifact_id}.json").unlink(missing_ok=True)
    return len(ids)
