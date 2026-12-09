"""Values that identify and describe stored artifacts."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

ArtifactId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
"""Identifier of one stored artifact (a random 128-bit value)."""


class ArtifactRef(BaseModel):
    """A reference to a stored artifact, safe to pass through block ports.

    Runners return this from an output port declared as ``artifact``; consumers
    pass it back to :meth:`~operad_studio.artifacts.ArtifactStore.read`.
    """

    model_config = ConfigDict(frozen=True)

    id: ArtifactId


class ArtifactMetadata(BaseModel):
    """What the store knows about an artifact apart from its bytes."""

    model_config = ConfigDict(frozen=True)

    id: ArtifactId
    kind: str = Field(min_length=1)
    size: int = Field(ge=0)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    block: str = Field(min_length=1)
    run: str = Field(min_length=1)
    filename: str | None = None
