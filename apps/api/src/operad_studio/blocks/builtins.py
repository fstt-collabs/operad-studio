"""Built-in mock blocks that exercise the contracts.

They declare ports, config schemas, and simple runners so pipelines can be
executed end to end without any real data or model libraries.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from operad_studio.blocks.contracts import BlockDefinition, BlockRunner, Port
from operad_studio.blocks.types import DATASET, NUMBER, list_of


class SourceConfig(BaseModel):
    path: str = Field(min_length=1, description="File to load the dataset from.")


class TransformConfig(BaseModel):
    strategy: Literal["scale", "normalize"] = "scale"
    columns: list[str] = Field(default_factory=list, description="Columns to transform.")


class SinkConfig(BaseModel):
    path: str = Field(min_length=1, description="File to write the dataset to.")


class TestNumberConfig(BaseModel):
    value: float = Field(default=1, allow_inf_nan=False, description="Number to emit.")


SOURCE = BlockDefinition.from_config_model(
    id="source",
    category="Test",
    name="Source",
    version="0.1.0",
    description="Load a dataset from a file.",
    config_model=SourceConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

TRANSFORM = BlockDefinition.from_config_model(
    id="transform",
    category="Test",
    name="Transform",
    version="0.1.0",
    description="Transform a dataset.",
    config_model=TransformConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

SINK = BlockDefinition.from_config_model(
    id="sink",
    category="Test",
    name="Sink",
    version="0.1.0",
    description="Write a dataset to a file.",
    config_model=SinkConfig,
    inputs=(Port(name="data", data_type=DATASET),),
)

TEST_NUMBER = BlockDefinition.from_config_model(
    id="test.number",
    category="Test",
    name="Test Number",
    version="0.1.0",
    description="Emit a configurable number for testing a pipeline.",
    config_model=TestNumberConfig,
    outputs=(Port(name="value", data_type=NUMBER),),
)

TEST_COLLECT_NUMBERS = BlockDefinition(
    id="test.collect_numbers",
    category="Test",
    name="Test Collect Numbers",
    version="0.1.0",
    description="Collect numbers in slot order, with an optional first number.",
    inputs=(
        Port(name="values", data_type=NUMBER, repeatable=True),
        Port(name="prefix", data_type=NUMBER, required=False),
    ),
    outputs=(Port(name="numbers", data_type=list_of(NUMBER)),),
)

BUILTIN_BLOCKS: tuple[BlockDefinition, ...] = (
    SOURCE,
    TRANSFORM,
    SINK,
    TEST_NUMBER,
    TEST_COLLECT_NUMBERS,
)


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


def run_test_number(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"value": TestNumberConfig.model_validate(config).value}


def run_test_collect_numbers(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any]
) -> Mapping[str, Any]:
    prefix = [inputs["prefix"]] if "prefix" in inputs else []
    return {"numbers": [*prefix, *inputs["values"]]}


BUILTIN_RUNNERS: dict[str, BlockRunner] = {
    "source": run_source,
    "transform": run_transform,
    "sink": run_sink,
    TEST_NUMBER.id: run_test_number,
    TEST_COLLECT_NUMBERS.id: run_test_collect_numbers,
}
