"""Local, file-backed storage for artifacts produced by blocks."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.artifacts.models import ArtifactMetadata, ArtifactRef
from operad_studio.paths import get_paths

_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class ArtifactEmitter(Protocol):
    """Write artifacts for one producing block in one run."""

    def __call__(self, data: bytes, *, kind: str) -> ArtifactRef: ...


class ArtifactStore:
    """Store artifact bytes and metadata as files under the app data dir.

    Each artifact gets a random id: its bytes live at ``objects/<id>`` and its
    metadata at ``metadata/<id>.json``. The run and producing block are recorded
    in the metadata, so a reference is just an id and can travel through block
    outputs unchanged.

    Like the block registries and the pipeline manager, a store holds no global
    state: create one and pass it to the code that needs it.
    """

    def __init__(self, root: Path | None = None) -> None:
        """Use ``root``, or the app's artifact directory when it is omitted."""
        base = root if root is not None else get_paths().artifacts
        self._root = Path(base).expanduser().resolve()

    @property
    def root(self) -> Path:
        """Directory holding the artifact files."""
        return self._root

    def write(self, data: bytes, *, kind: str, block: str, run: str) -> ArtifactRef:
        """Store ``data`` and return a reference to it."""
        artifact_id = uuid.uuid4().hex
        metadata = ArtifactMetadata(
            id=artifact_id,
            kind=kind,
            size=len(data),
            checksum=hashlib.sha256(data).hexdigest(),
            block=block,
            run=run,
        )

        objects = self._root / "objects"
        objects.mkdir(parents=True, exist_ok=True)
        object_path = objects / artifact_id
        object_path.write_bytes(data)

        metadata_dir = self._root / "metadata"
        metadata_dir.mkdir(parents=True, exist_ok=True)
        try:
            (metadata_dir / f"{artifact_id}.json").write_text(
                json.dumps(metadata.model_dump(mode="json")), encoding="utf-8"
            )
        except Exception:
            object_path.unlink(missing_ok=True)
            raise
        return ArtifactRef(id=artifact_id)

    def emitter(self, *, block: str, run: str) -> ArtifactEmitter:
        """Return a writer bound to one producing block and run.

        A runner can call it and return the resulting reference from an output
        port declared as ``artifact``.
        """

        def emit(data: bytes, *, kind: str) -> ArtifactRef:
            return self.write(data, kind=kind, block=block, run=run)

        return emit

    def read(self, artifact: ArtifactRef | str) -> bytes:
        """Return the bytes for ``artifact``, verifying their checksum."""
        metadata = self.get_metadata(artifact)
        try:
            data = (self._root / "objects" / metadata.id).read_bytes()
        except FileNotFoundError:
            raise ArtifactNotFoundError(f"artifact {metadata.id!r} not found") from None
        if hashlib.sha256(data).hexdigest() != metadata.checksum:
            raise ArtifactIntegrityError(f"artifact {metadata.id!r} failed checksum verification")
        return data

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
