"""Models for pipeline definitions and their wired form.

A :class:`PipelineDefinition` is what a user writes. A :class:`WiredPipeline`
is what validation produces: an ordered chain with every link resolved to a
concrete upstream port.
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from operad_studio.blocks.contracts import BlockDefinition

_INSTANCE_ID = re.compile(r"^[a-z][a-z0-9_]*$")

InstanceId = Annotated[str, Field(pattern=_INSTANCE_ID.pattern)]
"""Identifier of a block instance within one pipeline."""


class BlockInstance(BaseModel):
    """One configured use of a block in a pipeline."""

    model_config = ConfigDict(frozen=True)

    id: InstanceId
    block: str = Field(min_length=1)
    config: dict[str, Any] = Field(default_factory=dict)


class PortRef(BaseModel):
    """A port on a specific block instance, used at each end of a link."""

    model_config = ConfigDict(frozen=True)

    block: InstanceId
    port: str = Field(min_length=1)


class Link(BaseModel):
    """A connection from one output port to one input port."""

    model_config = ConfigDict(frozen=True)

    source: PortRef
    target: PortRef


class PipelineDefinition(BaseModel):
    """The parsed contents of a pipeline definition file."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    blocks: tuple[BlockInstance, ...] = Field(min_length=1)
    links: tuple[Link, ...] = ()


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


class WiredPipeline(BaseModel):
    """A validated pipeline: blocks in execution order with links resolved."""

    model_config = ConfigDict(frozen=True)

    name: str
    steps: tuple[WiredBlock, ...]
