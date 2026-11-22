"""Built-in mock blocks that exercise the contracts.

They declare ports, config schemas, and simple runners so pipelines can be
executed end to end without any real data or model libraries.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from operad_studio.blocks.contracts import BlockDefinition, BlockRunner, Port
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


def run_source(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Emit a mock dataset that records where it came from."""
    settings = SourceConfig.model_validate(config)
    return {"data": {"path": settings.path}}


def run_transform(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Wrap the incoming dataset with the transform settings."""
    settings = TransformConfig.model_validate(config)
    return {
        "data": {
            "input": inputs["data"],
            "strategy": settings.strategy,
            "columns": list(settings.columns),
        }
    }


def run_sink(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Consume the incoming dataset without producing any output."""
    SinkConfig.model_validate(config)
    return {}


BUILTIN_RUNNERS: dict[str, BlockRunner] = {
    "source": run_source,
    "transform": run_transform,
    "sink": run_sink,
}
