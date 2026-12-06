from operad_studio.blocks.builtins import (
    BUILTIN_BLOCKS,
    SINK,
    SOURCE,
    TEST_COLLECT_NUMBERS,
    TEST_NUMBER,
    TEST_SLEEP,
    TRANSFORM,
    run_test_collect_numbers,
    run_test_number,
    run_test_sleep,
)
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
    assert BUILTIN_BLOCKS == (
        SOURCE,
        TRANSFORM,
        SINK,
        TEST_NUMBER,
        TEST_SLEEP,
        TEST_COLLECT_NUMBERS,
    )
    for block in BUILTIN_BLOCKS:
        assert block.id
        assert block.name
        assert block.version
        assert block.description


def test_number_blocks_expose_slot_order_and_optional_prefix() -> None:
    first = run_test_number(config={"value": 3}, inputs={})["value"]
    second = run_test_number(config={"value": 7}, inputs={})["value"]
    assert run_test_collect_numbers(config={}, inputs={"values": [second, first]}) == {
        "numbers": [7, 3],
    }
    assert run_test_collect_numbers(config={}, inputs={"values": [first, second], "prefix": 0}) == {
        "numbers": [0, 3, 7]
    }


def test_sleep_block_passes_values_through() -> None:
    assert run_test_sleep(config={"seconds": 0}, inputs={}) == {"value": 0}
    assert run_test_sleep(config={"seconds": 0}, inputs={"value": 5}) == {"value": 5}
    assert [port.required for port in TEST_SLEEP.inputs] == [False]
