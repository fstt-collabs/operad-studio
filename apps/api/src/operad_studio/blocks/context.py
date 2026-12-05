"""Runtime services and identity handed to blocks that need them.

Mock runners only need config and inputs. Real blocks also read stored data
files and both persist and read artifacts, so the executor gives them a
:class:`BlockContext` when their runner declares a ``context`` parameter. A
context is immutable and bound to one run and one block instance;
:meth:`BlockContext.for_block` derives the next one as execution moves along the
pipeline.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

from operad_studio.artifacts.errors import ArtifactNotFoundError
from operad_studio.artifacts.models import ArtifactMetadata, ArtifactRef

if TYPE_CHECKING:
    from operad_studio.api.data_file_store import DataFileStore
    from operad_studio.artifacts.store import ArtifactStore
    from operad_studio.pipelines.models import InputBinding


InputKind = Literal["data_file", "artifact"]
InputObserver = Callable[[InputKind, str, str, str | None], None]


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
    repeatable_inputs: Mapping[str, tuple[InputBinding, ...]] = field(default_factory=dict)
    observe_input: InputObserver | None = None

    def for_block(
        self,
        block_id: str,
        *,
        repeatable_inputs: Mapping[str, tuple[InputBinding, ...]] | None = None,
    ) -> BlockContext:
        """Return the same services bound to another block instance."""
        return replace(self, block_id=block_id, repeatable_inputs=repeatable_inputs or {})

    def read_data_file(self, file_id: str) -> bytes:
        """Read a file stored in the run's project, verifying its checksum."""
        if self.data_files is None:
            raise RuntimeError("no data file store is available to this run")
        try:
            if self.project_id is not None:
                info = self.data_files.get(file_id)
                if info is None or info.project_id != self.project_id:
                    raise FileNotFoundError(f"unknown data file {file_id!r} in this project")
            data = self.data_files.read(file_id)
        except FileNotFoundError:
            if self.observe_input is not None:
                self.observe_input("data_file", file_id, self.block_id, None)
            raise
        if self.observe_input is not None:
            self.observe_input(
                "data_file", file_id, self.block_id, hashlib.sha256(data).hexdigest()
            )
        return data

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
        if self.observe_input is None:
            return self.artifacts.read(artifact)
        metadata = self.get_artifact_metadata(artifact)
        data = self.artifacts.read(artifact)
        if metadata.run != self.run_id:
            self.observe_input(
                "artifact", metadata.id, self.block_id, hashlib.sha256(data).hexdigest()
            )
        return data

    def get_artifact_metadata(self, artifact: ArtifactRef | str) -> ArtifactMetadata:
        """Return the metadata for a stored artifact."""
        if self.artifacts is None:
            raise RuntimeError("no artifact store is available to this run")
        if self.observe_input is None:
            return self.artifacts.get_metadata(artifact)
        artifact_id = artifact.id if isinstance(artifact, ArtifactRef) else artifact
        try:
            metadata = self.artifacts.get_metadata(artifact)
        except ArtifactNotFoundError:
            self.observe_input("artifact", artifact_id, self.block_id, None)
            raise
        if metadata.run != self.run_id:
            self.observe_input("artifact", artifact_id, self.block_id, metadata.checksum)
        return metadata
