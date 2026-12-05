import pytest
from pydantic import BaseModel, ValidationError

from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.types import DATASET, NUMBER


def test_port_defaults_and_validation() -> None:
    port = Port(name="data", data_type=DATASET)
    assert port.required is True

    with pytest.raises(ValidationError):
        Port(name="Data", data_type=DATASET)
    with pytest.raises(ValidationError):
        Port(name="", data_type=DATASET)


def test_block_id_pattern() -> None:
    assert BlockDefinition(id="builtin.source", name="Source", version="1.0.0").id
    with pytest.raises(ValidationError):
        BlockDefinition(id="Bad Id", name="Source", version="1.0.0")


def test_definition_rejects_duplicate_port_names() -> None:
    duplicate = Port(name="data", data_type=NUMBER)
    with pytest.raises(ValidationError, match="duplicate port names"):
        BlockDefinition(
            id="broken",
            name="Broken",
            version="1.0.0",
            inputs=(duplicate, duplicate),
        )


def test_repeatable_ports_are_input_only_and_omitted_when_unset() -> None:
    repeatable = Port(name="values", data_type=NUMBER, repeatable=True)
    assert repeatable.model_dump()["repeatable"] is True
    assert "repeatable" not in Port(name="value", data_type=NUMBER).model_dump()

    with pytest.raises(ValidationError, match="output ports cannot be repeatable"):
        BlockDefinition(
            id="broken",
            name="Broken",
            version="1.0.0",
            outputs=(repeatable,),
        )


def test_default_config_schema() -> None:
    block = BlockDefinition(id="empty", name="Empty", version="1.0.0")
    assert block.config_schema == {"type": "object", "properties": {}}
    assert block.inputs == ()
    assert block.outputs == ()


def test_config_schema_from_pydantic_model() -> None:
    class Config(BaseModel):
        path: str
        enabled: bool = True

    block = BlockDefinition.from_config_model(
        id="configured",
        name="Configured",
        version="1.0.0",
        config_model=Config,
    )
    assert block.config_schema["type"] == "object"
    assert set(block.config_schema["properties"]) == {"path", "enabled"}
    assert block.config_schema["required"] == ["path"]
