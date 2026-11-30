import pytest
from pydantic import ValidationError

from operad_studio.pipelines import (
    BlockInstance,
    Link,
    PipelineDefinition,
    PortRef,
)


def test_definition_parses_blocks_and_links() -> None:
    definition = PipelineDefinition.model_validate(
        {
            "name": "example",
            "blocks": [
                {"id": "load", "block": "source", "config": {"path": "in.csv"}},
                {"id": "save", "block": "sink"},
            ],
            "links": [
                {
                    "source": {"block": "load", "port": "data"},
                    "target": {"block": "save", "port": "data"},
                }
            ],
        }
    )

    assert definition.name == "example"
    assert definition.blocks[0].config == {"path": "in.csv"}
    assert definition.blocks[1].config == {}
    assert definition.links == (
        Link(
            source=PortRef(block="load", port="data"),
            target=PortRef(block="save", port="data"),
        ),
    )


def test_block_position_is_optional_and_round_trips() -> None:
    definition = PipelineDefinition.model_validate(
        {
            "name": "positioned",
            "blocks": [
                {"id": "load", "block": "source", "position": {"x": 128, "y": 64}},
                {"id": "save", "block": "sink"},
            ],
            "links": [],
        }
    )

    assert definition.blocks[0].position is not None
    assert (definition.blocks[0].position.x, definition.blocks[0].position.y) == (128, 64)
    assert definition.blocks[1].position is None
    assert definition.model_dump(mode="json")["blocks"][0]["position"] == {"x": 128, "y": 64}


def test_instance_ids_follow_the_identifier_pattern() -> None:
    with pytest.raises(ValidationError):
        BlockInstance(id="Bad Id", block="source")
    with pytest.raises(ValidationError):
        PortRef(block="1load", port="data")


def test_definition_requires_a_name_and_at_least_one_block() -> None:
    with pytest.raises(ValidationError):
        PipelineDefinition.model_validate({"blocks": [], "links": []})
    with pytest.raises(ValidationError):
        PipelineDefinition.model_validate({"name": "", "blocks": []})


def test_config_must_be_an_object() -> None:
    with pytest.raises(ValidationError):
        # Deliberately pass the wrong type to check the model's validation.
        BlockInstance(
            id="load",
            block="source",
            config="in.csv",  # pyright: ignore[reportArgumentType]
        )
