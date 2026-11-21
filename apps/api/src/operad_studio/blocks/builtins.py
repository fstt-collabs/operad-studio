"""Built-in mock blocks that exercise the contracts.

They declare ports and config schemas only. Loading, validation, wiring, and
execution belong to later parts of the pipeline core.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.types import DATASET


class SourceConfig(BaseModel):
    path: str = Field(min_length=1, description="File to load the dataset from.")


class TransformConfig(BaseModel):
    strategy: Literal["scale", "normalize"] = "scale"
    columns: list[str] = Field(default_factory=list, description="Columns to transform.")


class SinkConfig(BaseModel):
    path: str = Field(min_length=1, description="File to write the dataset to.")


SOURCE = BlockDefinition.from_config_model(
    id="source",
    name="Source",
    version="0.1.0",
    description="Load a dataset from a file.",
    config_model=SourceConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

TRANSFORM = BlockDefinition.from_config_model(
    id="transform",
    name="Transform",
    version="0.1.0",
    description="Transform a dataset.",
    config_model=TransformConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

SINK = BlockDefinition.from_config_model(
    id="sink",
    name="Sink",
    version="0.1.0",
    description="Write a dataset to a file.",
    config_model=SinkConfig,
    inputs=(Port(name="data", data_type=DATASET),),
)

BUILTIN_BLOCKS: tuple[BlockDefinition, ...] = (SOURCE, TRANSFORM, SINK)
