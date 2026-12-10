"""Models for pipeline definitions, their wired form, and run results.

A :class:`PipelineDefinition` is what a user writes. A :class:`WiredPipeline`
is what validation produces: an ordered graph with every link resolved to a
concrete upstream port. :class:`PipelineRunResult` reports what execution of a
wired pipeline did.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.status import RunStatus

_INSTANCE_ID = re.compile(r"^[a-z][a-z0-9_]*$")

InstanceId = Annotated[str, Field(pattern=_INSTANCE_ID.pattern)]
"""Identifier of a block instance within one pipeline."""


class CanvasPosition(BaseModel):
    """A block's position on the pipeline editor canvas."""

    model_config = ConfigDict(frozen=True)

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)


BlockPosition = CanvasPosition
"""Backwards-compatible name for the block position model."""


class CanvasViewport(BaseModel):
    """The pan and zoom state of the pipeline editor canvas."""

    model_config = ConfigDict(frozen=True)

    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    zoom: float = Field(gt=0, allow_inf_nan=False)


class BlockInstance(BaseModel):
    """One configured use of a block in a pipeline."""

    model_config = ConfigDict(frozen=True)

    id: InstanceId
    block: str = Field(min_length=1)
    config: dict[str, Any] = Field(default_factory=dict)
    position: CanvasPosition | None = None
    block_version: Annotated[str, Field(min_length=1, max_length=100)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class PortRef(BaseModel):
    """A port on a block instance; repeatable targets identify a stable slot."""

    model_config = ConfigDict(frozen=True)

    block: InstanceId
    port: str = Field(min_length=1)
    slot: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]+$")] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class Link(BaseModel):
    """A connection from one output port to one input port."""

    model_config = ConfigDict(frozen=True)

    source: PortRef
    target: PortRef


class PipelineDefinition(BaseModel):
    """A stored graph. Link order determines the order within repeatable inputs."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    blocks: tuple[BlockInstance, ...] = Field(min_length=1)
    links: tuple[Link, ...] = ()
    viewport: CanvasViewport | None = None


class InputBinding(BaseModel):
    """The upstream output that feeds one input of a wired block."""

    model_config = ConfigDict(frozen=True)

    block: InstanceId
    port: str = Field(min_length=1)


class WiredBlock(BaseModel):
    """A validated block instance with its config and resolved inputs."""

    model_config = ConfigDict(frozen=True)

    id: InstanceId
    definition: BlockDefinition
    config: dict[str, Any]
    inputs: dict[str, InputBinding] = Field(default_factory=dict)
    repeatable_inputs: dict[str, tuple[InputBinding, ...]] = Field(default_factory=dict)


class WiredPipeline(BaseModel):
    """A validated pipeline: blocks in execution order with links resolved."""

    model_config = ConfigDict(frozen=True)

    name: str
    steps: tuple[WiredBlock, ...]


class BlockResult(BaseModel):
    """What happened when one wired block was run.

    ``outputs`` holds the values produced by the block; ``error`` explains a
    failure or why a block was skipped after an earlier one failed.
    """

    model_config = ConfigDict(frozen=True)

    block: InstanceId
    status: RunStatus
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class PipelineRunResult(BaseModel):
    """Outcome of one execution of a wired pipeline.

    ``results`` follows the same order as ``WiredPipeline.steps``.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    status: RunStatus
    results: tuple[BlockResult, ...]
