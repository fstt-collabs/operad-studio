"""Runtime services and identity handed to blocks that need them.

Mock runners only need config and inputs. Real blocks also read stored data
files and both persist and read artifacts, so the executor gives them a
:class:`BlockContext` when their runner declares a ``context`` parameter. A
context is immutable and bound to one run and one block instance;
:meth:`BlockContext.for_block` derives the next one as execution moves along the
pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from operad_studio.artifacts.models import ArtifactRef

if TYPE_CHECKING:
    from operad_studio.api.data_file_store import DataFileStore
    from operad_studio.artifacts.store import ArtifactStore


@dataclass(frozen=True, slots=True)
class BlockContext:
    """Identity and services available to one block during one run.

    ``data_files`` and ``artifacts`` are optional so the executor and unit
    tests can run without a database or app data directory. A runner that uses
    the corresponding helper without a store gets a clear error instead of an
    attribute failure. ``project_id`` may be ``None`` for runs started without
    a stored project.
    """

    run_id: str
    block_id: str = ""
    project_id: str | None = None
    data_files: DataFileStore | None = None
    artifacts: ArtifactStore | None = None

    def for_block(self, block_id: str) -> BlockContext:
        """Return the same services bound to another block instance."""
        return replace(self, block_id=block_id)

    def for_process(self) -> BlockProcessSpec:
        """Return a picklable description of this context for a worker process.

        Stores hold database sessions and cannot cross a process boundary, so
        only their roots travel; the worker rebuilds the stores from them.
        """
        return BlockProcessSpec(
            run_id=self.run_id,
            block_id=self.block_id,
            project_id=self.project_id,
            data_root=self.data_files.root if self.data_files is not None else None,
            artifact_root=self.artifacts.root if self.artifacts is not None else None,
        )

    def read_data_file(self, file_id: str) -> bytes:
        """Read a file stored in the run's project, verifying its checksum."""
        if self.data_files is None:
            raise RuntimeError("no data file store is available to this run")
        if self.project_id is not None:
            info = self.data_files.get(file_id)
            if info is None or info.project_id != self.project_id:
                raise FileNotFoundError(f"unknown data file {file_id!r} in this project")
        return self.data_files.read(file_id)

    def emit_artifact(self, data: bytes, *, kind: str) -> ArtifactRef:
        """Store bytes as an artifact produced by this block in this run."""
        if self.artifacts is None:
            raise RuntimeError("no artifact store is available to this run")
        emitter = self.artifacts.emitter(block=self.block_id, run=self.run_id)
        return emitter(data, kind=kind)

    def read_artifact(self, artifact: ArtifactRef | str) -> bytes:
        """Read the bytes of a stored artifact, verifying its checksum."""
        if self.artifacts is None:
            raise RuntimeError("no artifact store is available to this run")
        return self.artifacts.read(artifact)


@dataclass(frozen=True, slots=True)
class BlockProcessSpec:
    """Picklable identity and service roots for one block in a worker process."""

    run_id: str
    block_id: str = ""
    project_id: str | None = None
    data_root: Path | None = None
    artifact_root: Path | None = None
    handoff_root: Path | None = None
    """Run-scoped staging root for values passed into a process block."""

    def restore(self) -> BlockContext:
        """Rebuild a usable context in the worker process."""
        from operad_studio.api.data_file_store import DataFileStore
        from operad_studio.api.db import SessionLocal
        from operad_studio.artifacts.store import ArtifactStore

        return BlockContext(
            run_id=self.run_id,
            block_id=self.block_id,
            project_id=self.project_id,
            data_files=DataFileStore(root=self.data_root) if self.data_root is not None else None,
            artifacts=(
                ArtifactStore(root=self.artifact_root, session_factory=SessionLocal)
                if self.artifact_root is not None
                else None
            ),
        )
