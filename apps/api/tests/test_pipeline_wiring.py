from typing import Any

import pytest

from operad_studio.blocks import (
    ANY,
    DATASET,
    NUMBER,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
    builtin_registry,
)
from operad_studio.pipelines import (
    CycleError,
    DuplicateBlockInstanceError,
    IncompatiblePortTypeError,
    InputBinding,
    MissingRequiredInputError,
    MultipleInputLinksError,
    PipelineExecutor,
    PipelineManager,
    UnknownBlockError,
    UnknownPortError,
)
from operad_studio.pipelines.models import PipelineDefinition


def _instance(block_id: str, block: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"id": block_id, "block": block}
    if config is None and block in {"source", "sink"}:
        config = {"path": f"{block_id}.csv"}
    if config is not None:
        result["config"] = config
    return result


def _link(source: tuple[str, str], target: tuple[str, str]) -> dict[str, Any]:
    return {
        "source": {"block": source[0], "port": source[1]},
        "target": {"block": target[0], "port": target[1]},
    }


def _pipeline(blocks: list[dict[str, Any]], links: list[dict[str, Any]]) -> dict[str, Any]:
    return {"name": "test", "blocks": blocks, "links": links}


def _registry(*definitions: BlockDefinition) -> BlockRegistry:
    registry = BlockRegistry()
    for definition in definitions:
        registry.register(definition)
    return registry


@pytest.fixture
def repeatable_pipeline() -> tuple[PipelineManager, dict[str, Any]]:
    source = BlockDefinition(
        id="number_source",
        name="Number source",
        version="1",
        outputs=(Port(name="value", data_type=NUMBER), Port(name="data", data_type=DATASET)),
    )
    sink = BlockDefinition(
        id="collector",
        name="Collector",
        version="1",
        inputs=(
            Port(name="values", data_type=NUMBER, repeatable=True),
            Port(name="extras", data_type=NUMBER, repeatable=True, required=False),
            Port(name="fixed", data_type=NUMBER, required=False),
        ),
    )
    blocks = [
        _instance("first", source.id, {"value": 1}),
        _instance("second", source.id, {"value": 2}),
        _instance("collect", sink.id),
    ]
    first = _link(("first", "value"), ("collect", "values"))
    first["target"]["slot"] = "first-slot"
    second = _link(("second", "value"), ("collect", "values"))
    second["target"]["slot"] = "second-slot"
    fixed = _link(("second", "value"), ("collect", "fixed"))
    return PipelineManager(_registry(source, sink)), _pipeline(blocks, [second, fixed, first])


def test_repeatable_inputs_run_in_link_order(
    repeatable_pipeline: tuple[PipelineManager, dict[str, Any]],
) -> None:
    manager, definition = repeatable_pipeline
    runners = BlockRunnerRegistry()
    runners.register(
        "number_source", lambda *, config, inputs: {"value": config["value"], "data": []}
    )
    runners.register("collector", lambda *, config, inputs: dict(inputs))
    executor = PipelineExecutor(runners)
    try:
        second, fixed, first = definition["links"]
        for links, expected in (
            ([second, fixed, first], [2, 1]),
            ([first, fixed, second], [1, 2]),
            ([first, fixed], [1]),
        ):
            draft = {**definition, "links": links}
            serialized = PipelineDefinition.model_validate(draft).model_dump(mode="json")
            assert serialized["links"] == links
            result = executor.run(manager.parse(serialized))
            assert result.results[-1].outputs == {"values": expected, "extras": [], "fixed": 2}
    finally:
        executor.close()


def test_repeatable_input_validation(
    repeatable_pipeline: tuple[PipelineManager, dict[str, Any]],
) -> None:
    manager, definition = repeatable_pipeline
    second, fixed, first = definition["links"]
    assert manager.validate(definition).valid
    cases = [
        ([fixed], "missing_required_input"),
        ([first, first], "multiple_input_links"),
        ([second, _link(("first", "value"), ("collect", "values"))], "missing_slot"),
        ([second, {**fixed, "target": {**fixed["target"], "slot": "extra"}}], "unexpected_slot"),
        ([{**first, "source": {**first["source"], "port": "data"}}], "incompatible_types"),
        ([{**first, "source": {**first["source"], "slot": "extra"}}], "unexpected_slot"),
    ]
    for links, code in cases:
        report = manager.validate({**definition, "links": links})
        assert not report.valid
        assert report.issues[0].code == code


def test_linear_builtin_pipeline_is_wired_in_order() -> None:
    manager = PipelineManager(builtin_registry())
    pipeline = manager.parse(
        _pipeline(
            [
                _instance("load", "source", {"path": "in.csv"}),
                _instance("scale", "transform"),
                _instance("save", "sink"),
            ],
            [
                _link(("load", "data"), ("scale", "data")),
                _link(("scale", "data"), ("save", "data")),
            ],
        )
    )

    assert [step.id for step in pipeline.steps] == ["load", "scale", "save"]
    assert pipeline.steps[0].config == {"path": "in.csv"}
    assert pipeline.steps[1].definition.id == "transform"
    assert pipeline.steps[1].inputs == {"data": InputBinding(block="load", port="data")}
    assert pipeline.steps[2].inputs == {"data": InputBinding(block="scale", port="data")}


def test_unknown_block_is_rejected() -> None:
    manager = PipelineManager(builtin_registry())
    with pytest.raises(UnknownBlockError, match="unknown block 'nope'"):
        manager.parse(_pipeline([_instance("load", "nope")], []))


def test_duplicate_instance_ids_are_rejected() -> None:
    manager = PipelineManager(builtin_registry())
    with pytest.raises(DuplicateBlockInstanceError, match="duplicate block instance id 'load'"):
        manager.parse(_pipeline([_instance("load", "source"), _instance("load", "sink")], []))


def test_unknown_ports_are_rejected() -> None:
    manager = PipelineManager(builtin_registry())
    blocks = [_instance("load", "source"), _instance("save", "sink")]

    with pytest.raises(UnknownPortError, match="unknown output port 'wrong'"):
        manager.parse(_pipeline(blocks, [_link(("load", "wrong"), ("save", "data"))]))
    with pytest.raises(UnknownPortError, match="unknown input port 'wrong'"):
        manager.parse(_pipeline(blocks, [_link(("load", "data"), ("save", "wrong"))]))


def test_link_to_unknown_instance_is_rejected() -> None:
    manager = PipelineManager(builtin_registry())
    with pytest.raises(UnknownBlockError, match="unknown instance 'missing'"):
        manager.parse(
            _pipeline(
                [_instance("save", "sink")],
                [_link(("missing", "data"), ("save", "data"))],
            )
        )


def test_required_input_without_link_is_rejected() -> None:
    manager = PipelineManager(builtin_registry())
    with pytest.raises(MissingRequiredInputError, match=r"scale\.data"):
        manager.parse(
            _pipeline(
                [_instance("load", "source"), _instance("scale", "transform")],
                [],
            )
        )


def test_incompatible_port_types_are_rejected() -> None:
    number_source = BlockDefinition(
        id="number_source",
        name="Number source",
        version="1.0.0",
        outputs=(Port(name="value", data_type=NUMBER),),
    )
    dataset_sink = BlockDefinition(
        id="dataset_sink",
        name="Dataset sink",
        version="1.0.0",
        inputs=(Port(name="data", data_type=DATASET),),
    )
    manager = PipelineManager(_registry(number_source, dataset_sink))

    with pytest.raises(IncompatiblePortTypeError, match="incompatible"):
        manager.parse(
            _pipeline(
                [_instance("source", "number_source"), _instance("sink", "dataset_sink")],
                [_link(("source", "value"), ("sink", "data"))],
            )
        )


def test_any_matches_a_concrete_port() -> None:
    any_source = BlockDefinition(
        id="any_source",
        name="Any source",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    dataset_sink = BlockDefinition(
        id="dataset_sink",
        name="Dataset sink",
        version="1.0.0",
        inputs=(Port(name="data", data_type=DATASET),),
    )
    manager = PipelineManager(_registry(any_source, dataset_sink))
    pipeline = manager.parse(
        _pipeline(
            [_instance("source", "any_source"), _instance("sink", "dataset_sink")],
            [_link(("source", "value"), ("sink", "data"))],
        )
    )
    assert [step.id for step in pipeline.steps] == ["source", "sink"]


def test_two_links_into_one_input_are_rejected() -> None:
    source = BlockDefinition(
        id="source",
        name="Source",
        version="1.0.0",
        outputs=(Port(name="data", data_type=DATASET),),
    )
    sink = BlockDefinition(
        id="sink",
        name="Sink",
        version="1.0.0",
        inputs=(Port(name="data", data_type=DATASET),),
    )
    manager = PipelineManager(_registry(source, sink))

    with pytest.raises(MultipleInputLinksError, match="more than one incoming link"):
        manager.parse(
            _pipeline(
                [
                    _instance("first", "source"),
                    _instance("second", "source"),
                    _instance("sink", "sink"),
                ],
                [
                    _link(("first", "data"), ("sink", "data")),
                    _link(("second", "data"), ("sink", "data")),
                ],
            )
        )


def test_fan_out_is_wired_in_topological_order() -> None:
    source = BlockDefinition(
        id="source",
        name="Source",
        version="1.0.0",
        outputs=(Port(name="data", data_type=DATASET),),
    )
    sink = BlockDefinition(
        id="sink",
        name="Sink",
        version="1.0.0",
        inputs=(Port(name="data", data_type=DATASET),),
    )
    manager = PipelineManager(_registry(source, sink))

    pipeline = manager.parse(
        _pipeline(
            [
                _instance("source", "source"),
                _instance("second", "sink"),
                _instance("first", "sink"),
            ],
            [
                _link(("source", "data"), ("second", "data")),
                _link(("source", "data"), ("first", "data")),
            ],
        )
    )

    assert [step.id for step in pipeline.steps] == ["source", "first", "second"]


def test_fan_in_resolves_both_upstream_ports() -> None:
    source = BlockDefinition(
        id="source",
        name="Source",
        version="1.0.0",
        outputs=(Port(name="data", data_type=DATASET),),
    )
    join = BlockDefinition(
        id="join",
        name="Join",
        version="1.0.0",
        inputs=(
            Port(name="left", data_type=DATASET),
            Port(name="right", data_type=DATASET),
        ),
        outputs=(Port(name="data", data_type=DATASET),),
    )
    sink = BlockDefinition(
        id="sink",
        name="Sink",
        version="1.0.0",
        inputs=(Port(name="data", data_type=DATASET),),
    )
    manager = PipelineManager(_registry(source, join, sink))

    pipeline = manager.parse(
        _pipeline(
            [
                _instance("b", "source"),
                _instance("a", "source"),
                _instance("join", "join"),
                _instance("save", "sink"),
            ],
            [
                _link(("b", "data"), ("join", "right")),
                _link(("a", "data"), ("join", "left")),
                _link(("join", "data"), ("save", "data")),
            ],
        )
    )

    assert [step.id for step in pipeline.steps] == ["a", "b", "join", "save"]
    assert pipeline.steps[2].inputs == {
        "left": InputBinding(block="a", port="data"),
        "right": InputBinding(block="b", port="data"),
    }


def test_cycles_are_rejected() -> None:
    passthrough = BlockDefinition(
        id="passthrough",
        name="Passthrough",
        version="1.0.0",
        inputs=(Port(name="in", data_type=ANY),),
        outputs=(Port(name="out", data_type=ANY),),
    )
    manager = PipelineManager(_registry(passthrough))

    with pytest.raises(CycleError, match="cycle"):
        manager.parse(
            _pipeline(
                [_instance("a", "passthrough"), _instance("b", "passthrough")],
                [
                    _link(("a", "out"), ("b", "in")),
                    _link(("b", "out"), ("a", "in")),
                ],
            )
        )

    with pytest.raises(CycleError, match="cycle"):
        manager.parse(
            _pipeline(
                [_instance("a", "passthrough")],
                [_link(("a", "out"), ("a", "in"))],
            )
        )


def test_optional_inputs_may_be_unconnected() -> None:
    optional = BlockDefinition(
        id="optional",
        name="Optional",
        version="1.0.0",
        inputs=(Port(name="hint", data_type=DATASET, required=False),),
    )
    manager = PipelineManager(_registry(optional))
    pipeline = manager.parse(_pipeline([_instance("only", "optional")], []))

    assert pipeline.steps[0].inputs == {}


def test_unconnected_blocks_are_ordered_deterministically() -> None:
    manager = PipelineManager(builtin_registry())
    pipeline = manager.parse(
        _pipeline([_instance("second", "source"), _instance("first", "source")], [])
    )
    assert [step.id for step in pipeline.steps] == ["first", "second"]
