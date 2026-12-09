"""Local, file-backed storage for artifacts produced by blocks."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TextIO

from pydantic import ValidationError
from sqlalchemy.orm import Session

from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.artifacts.models import ArtifactMetadata, ArtifactRef
from operad_studio.paths import get_paths

_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class ArtifactEmitter(Protocol):
    """Write artifacts for one producing block in one run."""

    def __call__(self, data: bytes, *, kind: str, filename: str | None = None) -> ArtifactRef: ...


class ArtifactStore:
    """Store artifact bytes and metadata as files under the app data dir.

    Each artifact gets a random id: its bytes live at ``objects/<id>`` and its
    metadata at ``metadata/<id>.json``. The run and producing block are recorded
    in the metadata, so a reference is just an id and can travel through block
    outputs unchanged. With a ``session_factory``, the same metadata is also
    written to the ``artifact_metadata`` table.

    Like the block registries and the pipeline manager, a store holds no global
    state: create one and pass it to the code that needs it.
    """

    def __init__(
        self,
        root: Path | None = None,
        session_factory: Callable[[], Session] | None = None,
    ) -> None:
        """Use ``root``, or the app's artifact directory when it is omitted.

        Pass ``session_factory`` to also record each artifact's metadata in
        the application database. Without it the store stays purely file-based,
        which keeps standalone use independent of the database.
        """
        base = root if root is not None else get_paths().artifacts
        self._root = Path(base).expanduser().resolve()
        self._sessions = session_factory

    @property
    def root(self) -> Path:
        """Directory holding the artifact files."""
        return self._root

    def write(
        self, data: bytes, *, kind: str, block: str, run: str, filename: str | None = None
    ) -> ArtifactRef:
        """Store ``data`` and return a reference to it."""
        artifact_id = uuid.uuid4().hex
        metadata = ArtifactMetadata(
            id=artifact_id,
            kind=kind,
            size=len(data),
            checksum=hashlib.sha256(data).hexdigest(),
            block=block,
            run=run,
            filename=filename,
        )

        objects = self._root / "objects"
        objects.mkdir(parents=True, exist_ok=True)
        object_path = objects / artifact_id
        object_path.write_bytes(data)

        metadata_dir = self._root / "metadata"
        metadata_dir.mkdir(parents=True, exist_ok=True)
        metadata_path = metadata_dir / f"{artifact_id}.json"
        try:
            metadata_path.write_text(json.dumps(metadata.model_dump(mode="json")), encoding="utf-8")
            if self._sessions is not None:
                self._persist_metadata(metadata)
        except Exception:
            metadata_path.unlink(missing_ok=True)
            object_path.unlink(missing_ok=True)
            raise
        return ArtifactRef(id=artifact_id)

    def _persist_metadata(self, metadata: ArtifactMetadata) -> None:
        """Store the same metadata as a row, linked to its run when it exists."""
        from operad_studio.api.models import ArtifactMetadataRecord, PipelineRun

        assert self._sessions is not None
        with self._sessions() as session:
            run = session.get(PipelineRun, metadata.run)
            session.add(
                ArtifactMetadataRecord(
                    id=metadata.id,
                    kind=metadata.kind,
                    size=metadata.size,
                    checksum=metadata.checksum,
                    block=metadata.block,
                    run_id=run.id if run is not None else None,
                    filename=metadata.filename,
                )
            )
            session.commit()

    def emitter(self, *, block: str, run: str) -> ArtifactEmitter:
        """Return a writer bound to one producing block and run.

        A runner can call it and return the resulting reference from an output
        port declared as ``artifact``.
        """

        def emit(data: bytes, *, kind: str, filename: str | None = None) -> ArtifactRef:
            return self.write(data, kind=kind, block=block, run=run, filename=filename)

        return emit

    def open_text_preview(self, artifact: ArtifactRef | str) -> TextIO:
        metadata = self.get_metadata(artifact)
        try:
            return (self._root / "objects" / metadata.id).open(
                encoding="utf-8-sig", errors="replace", newline=""
            )
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"artifact {metadata.id!r} not found") from None

    def read(
        self,
        artifact: ArtifactRef | str,
        *,
        limit: int | None = None,
        expected_checksum: str | None = None,
    ) -> bytes:
        """Read a preview prefix, or read and verify the full artifact."""
        metadata = self.get_metadata(artifact)
        if expected_checksum is not None and metadata.checksum != expected_checksum:
            raise ArtifactIntegrityError(f"artifact {metadata.id!r} changed before it was read")
        path = self._root / "objects" / metadata.id
        try:
            if limit is not None:
                with path.open("rb") as file:
                    return file.read(limit)
            data = path.read_bytes()
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"artifact {metadata.id!r} not found") from None
        if hashlib.sha256(data).hexdigest() != metadata.checksum:
            raise ArtifactIntegrityError(f"artifact {metadata.id!r} failed checksum verification")
        return data

    def verified_checksum(self, artifact_id: str) -> str:
        """Verify the current artifact without loading it all into memory."""
        metadata = self.get_metadata(artifact_id)
        try:
            with (self._root / "objects" / metadata.id).open("rb") as file:
                checksum = hashlib.file_digest(file, "sha256").hexdigest()
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"artifact {artifact_id!r} not found") from None
        if checksum != metadata.checksum:
            raise ArtifactIntegrityError(f"artifact {artifact_id!r} failed checksum verification")
        return checksum

    def remove_files(self, artifact_ids: list[str]) -> None:
        """Remove artifact objects after their metadata rows have been deleted."""
        for artifact_id in artifact_ids:
            if not _ID_PATTERN.fullmatch(artifact_id):
                continue
            (self._root / "objects" / artifact_id).unlink(missing_ok=True)
            (self._root / "metadata" / f"{artifact_id}.json").unlink(missing_ok=True)

    def get_metadata(self, artifact: ArtifactRef | str) -> ArtifactMetadata:
        """Return the metadata for ``artifact``."""
        artifact_id = artifact.id if isinstance(artifact, ArtifactRef) else artifact
        if not _ID_PATTERN.fullmatch(artifact_id):
            raise ArtifactNotFoundError(f"artifact {artifact_id!r} not found")

        path = self._root / "metadata" / f"{artifact_id}.json"
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"artifact {artifact_id!r} not found") from None
        try:
            metadata = ArtifactMetadata.model_validate_json(raw)
        except ValidationError as error:
            raise ArtifactIntegrityError(
                f"artifact {artifact_id!r} has invalid metadata: {error}"
            ) from error
        if metadata.id != artifact_id:
            raise ArtifactIntegrityError(
                f"artifact {artifact_id!r} has metadata for {metadata.id!r}"
            )
        return metadata
