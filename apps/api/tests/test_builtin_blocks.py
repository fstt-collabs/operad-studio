from operad_studio.blocks.builtins import BUILTIN_BLOCKS, SINK, SOURCE, TRANSFORM
from operad_studio.blocks.types import DATASET


def test_mock_block_wiring() -> None:
    assert SOURCE.inputs == ()
    assert [port.name for port in SOURCE.outputs] == ["data"]
    assert SOURCE.outputs[0].data_type == DATASET

    assert [port.name for port in TRANSFORM.inputs] == ["data"]
    assert TRANSFORM.inputs[0].data_type == DATASET
    assert TRANSFORM.inputs[0].required is True
    assert [port.name for port in TRANSFORM.outputs] == ["data"]
    assert TRANSFORM.outputs[0].data_type == DATASET

    assert [port.name for port in SINK.inputs] == ["data"]
    assert SINK.inputs[0].data_type == DATASET
    assert SINK.outputs == ()


def test_config_schemas() -> None:
    assert set(SOURCE.config_schema["properties"]) == {"path"}
    assert SOURCE.config_schema["required"] == ["path"]

    assert set(TRANSFORM.config_schema["properties"]) == {"strategy", "columns"}
    assert "required" not in TRANSFORM.config_schema
    assert TRANSFORM.config_schema["properties"]["strategy"]["default"] == "scale"

    assert set(SINK.config_schema["properties"]) == {"path"}
    assert SINK.config_schema["required"] == ["path"]


def test_builtin_definitions_have_metadata() -> None:
    assert len(BUILTIN_BLOCKS) == 3
    for block in BUILTIN_BLOCKS:
        assert block.id
        assert block.name
        assert block.version
        assert block.description
