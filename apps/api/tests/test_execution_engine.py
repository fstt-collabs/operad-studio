import threading
import time
from collections.abc import Mapping
from typing import Any

import pytest
from pydantic import ValidationError

from operad_studio.blocks import (
    ANY,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus, WiredPipeline
from operad_studio.pipelines.models import PipelineDefinition
from operad_studio.runs.events import BlockFailed, RunEvent
from operad_studio.runs.recorder import RunRecorder


def _instance(block_id: str, block: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"id": block_id, "block": block}
    if config is not None:
        result["config"] = config
    return result


def _link(source: tuple[str, str], target: tuple[str, str]) -> dict[str, Any]:
    return {
        "source": {"block": source[0], "port": source[1]},
        "target": {"block": target[0], "port": target[1]},
    }


def _wired(
    registry: BlockRegistry, blocks: list[dict[str, Any]], links: list[dict[str, Any]]
) -> WiredPipeline:
    definition: dict[str, Any] = {"name": "test", "blocks": blocks, "links": links}
    return PipelineManager(registry).parse(definition)


def _registry(*definitions: BlockDefinition) -> BlockRegistry:
    registry = BlockRegistry()
    for definition in definitions:
        registry.register(definition)
    return registry


def _value_blocks() -> tuple[BlockDefinition, BlockDefinition]:
    producer = BlockDefinition(
        id="producer",
        name="Producer",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    consumer = BlockDefinition(
        id="consumer",
        name="Consumer",
        version="1.0.0",
        inputs=(Port(name="value", data_type=ANY),),
    )
    return producer, consumer


def test_builtin_pipeline_runs_end_to_end() -> None:
    pipeline = _wired(
        builtin_registry(),
        [
            _instance("load", "source", {"path": "in.csv"}),
            _instance("scale", "transform", {"strategy": "normalize", "columns": ["a"]}),
            _instance("save", "sink", {"path": "out.csv"}),
        ],
        [
            _link(("load", "data"), ("scale", "data")),
            _link(("scale", "data"), ("save", "data")),
        ],
    )

    run = PipelineExecutor(builtin_runner_registry()).run(pipeline)

    assert run.name == "test"
    assert run.status is RunStatus.SUCCEEDED
    assert [result.block for result in run.results] == ["load", "scale", "save"]
    assert [result.status for result in run.results] == [RunStatus.SUCCEEDED] * 3
    assert all(result.error is None for result in run.results)
    assert run.results[0].outputs == {"data": {"path": "in.csv"}}
    assert run.results[1].outputs["data"] == {
        "input": {"path": "in.csv"},
        "strategy": "normalize",
        "columns": ["a"],
    }
    assert run.results[2].outputs == {}


def test_runner_receives_config_and_resolved_inputs() -> None:
    calls: list[tuple[dict[str, Any], dict[str, Any]]] = []

    def produce(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append((dict(config), dict(inputs)))
        return {"value": config["value"]}

    def consume(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append((dict(config), dict(inputs)))
        return {}

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    runners.register("consumer", consume)
    producer, consumer = _value_blocks()
    pipeline = _wired(
        _registry(producer, consumer),
        [_instance("first", "producer", {"value": 7}), _instance("second", "consumer")],
        [_link(("first", "value"), ("second", "value"))],
    )

    run = PipelineExecutor(runners).run(pipeline)

    assert calls == [({"value": 7}, {}), ({}, {"value": 7})]
    assert run.status is RunStatus.SUCCEEDED
    assert run.results[0].outputs == {"value": 7}


def test_runner_failure_is_reported_per_block_and_downstream_is_skipped() -> None:
    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        raise ValueError("bad config")

    def passthrough(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return dict(inputs)

    runners = BlockRunnerRegistry()
    runners.register("producer", explode)
    runners.register("consumer", passthrough)
    producer, consumer = _value_blocks()
    pipeline = _wired(
        _registry(producer, consumer),
        [_instance("first", "producer", {}), _instance("second", "consumer")],
        [_link(("first", "value"), ("second", "value"))],
    )

    run = PipelineExecutor(runners).run(pipeline)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert run.results[0].error == "ValueError: bad config"
    assert run.results[0].outputs == {}
    assert run.results[1].status is RunStatus.SKIPPED
    assert run.results[1].error == "skipped after failure in 'first'"
    assert run.results[1].outputs == {}


def test_missing_runner_is_reported_per_block() -> None:
    pipeline = _wired(builtin_registry(), [_instance("load", "source", {"path": "in.csv"})], [])
    events: list[RunEvent] = []
    recorder = RunRecorder(observers=[events.append])

    run = PipelineExecutor(BlockRunnerRegistry()).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert "UnknownRunnerError" in str(run.results[0].error)
    assert "source" in str(run.results[0].error)
    (failure,) = (event for event in events if isinstance(event, BlockFailed))
    assert failure.issue is not None
    assert failure.issue.code == "block_execution_failed"
    assert failure.issue.block == "load"
    assert "Traceback (most recent call last)" in recorder.record.block("load").logs[0].message


@pytest.mark.parametrize(
    ("produced", "expected", "code", "port", "side"),
    [
        (42, "instead of a mapping", "block_execution_failed", None, None),
        ({}, "did not produce output(s): value", "missing_block_output", "value", "output"),
    ],
)
def test_invalid_runner_outputs_are_reported(
    produced: Any, expected: str, code: str, port: str | None, side: str | None
) -> None:
    def bad_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Any:
        return produced

    runners = BlockRunnerRegistry()
    runners.register("producer", bad_runner)
    producer, _ = _value_blocks()
    pipeline = _wired(_registry(producer), [_instance("only", "producer")], [])

    events: list[RunEvent] = []
    recorder = RunRecorder(observers=[events.append])
    run = PipelineExecutor(runners).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert expected in str(run.results[0].error)
    (failure,) = (event for event in events if isinstance(event, BlockFailed))
    assert failure.issue is not None
    assert (failure.issue.code, failure.issue.port, failure.issue.side) == (code, port, side)


def test_failed_config_validation_is_reported_per_block() -> None:
    pipeline = _wired(builtin_registry(), [_instance("load", "source", {"path": "in.csv"})], [])
    # Exercise the executor directly with invalid config after bypassing preflight.
    invalid_step = pipeline.steps[0].model_copy(update={"config": {}})
    pipeline = pipeline.model_copy(update={"steps": (invalid_step,)})
    recorder = RunRecorder()

    run = PipelineExecutor(builtin_runner_registry()).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert "ValidationError" in str(run.results[0].error)
    issue = recorder.record.blocks[0].issue
    assert issue is not None
    assert issue.code == "invalid_block_config"
    assert issue.block == "load"
    assert issue.field_path == ("path",)


def test_cancellation_before_a_block_skips_all_blocks() -> None:
    pipeline = _wired(builtin_registry(), [_instance("load", "source", {"path": "in.csv"})], [])

    run = PipelineExecutor(builtin_runner_registry()).run(pipeline, should_cancel=lambda: True)

    assert run.status is RunStatus.CANCELLED
    assert run.results[0].status is RunStatus.SKIPPED
    assert run.results[0].error == "cancelled"


def test_cancellation_during_the_last_block_marks_the_run_cancelled() -> None:
    seen: list[bool] = []

    def produce(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        seen.append(True)
        return {"value": 1}

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    producer, _ = _value_blocks()
    pipeline = _wired(_registry(producer), [_instance("only", "producer")], [])

    run = PipelineExecutor(runners).run(pipeline, should_cancel=lambda: bool(seen))

    assert run.status is RunStatus.CANCELLED
    assert run.results[0].status is RunStatus.SUCCEEDED


def test_fan_in_resolves_inputs_from_both_branches() -> None:
    producer = BlockDefinition(
        id="producer",
        name="Producer",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    join = BlockDefinition(
        id="join",
        name="Join",
        version="1.0.0",
        inputs=(Port(name="left", data_type=ANY), Port(name="right", data_type=ANY)),
        outputs=(Port(name="value", data_type=ANY),),
    )
    runners = BlockRunnerRegistry()
    runners.register("producer", lambda *, config, inputs: {"value": config["value"]})
    runners.register(
        "join",
        lambda *, config, inputs: {"value": inputs["left"] + inputs["right"]},
    )
    pipeline = _wired(
        _registry(producer, join),
        [
            _instance("b", "producer", {"value": 2}),
            _instance("a", "producer", {"value": 1}),
            _instance("sum", "join"),
        ],
        [
            _link(("b", "value"), ("sum", "right")),
            _link(("a", "value"), ("sum", "left")),
        ],
    )

    run = PipelineExecutor(runners).run(pipeline)

    assert [result.block for result in run.results] == ["a", "b", "sum"]
    assert run.status is RunStatus.SUCCEEDED
    assert run.results[2].outputs == {"value": 3}


def test_failure_skips_dependents_but_keeps_independent_branches() -> None:
    producer = BlockDefinition(
        id="producer",
        name="Producer",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    join = BlockDefinition(
        id="join",
        name="Join",
        version="1.0.0",
        inputs=(Port(name="left", data_type=ANY), Port(name="right", data_type=ANY)),
        outputs=(Port(name="value", data_type=ANY),),
    )
    consumer = BlockDefinition(
        id="consumer",
        name="Consumer",
        version="1.0.0",
        inputs=(Port(name="value", data_type=ANY),),
    )

    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        raise ValueError("boom")

    runners = BlockRunnerRegistry()
    runners.register("producer", lambda *, config, inputs: {"value": config["value"]})
    runners.register("explode", explode)
    runners.register("join", lambda *, config, inputs: {"value": inputs["left"]})
    runners.register("consumer", lambda *, config, inputs: {})
    bad = BlockDefinition(
        id="explode",
        name="Explode",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    registry = _registry(producer, bad, join, consumer)
    pipeline = _wired(
        registry,
        [
            _instance("bad", "explode"),
            _instance("good", "producer", {"value": 1}),
            _instance("other", "producer", {"value": 2}),
            _instance("sum", "join"),
            _instance("sink", "consumer"),
        ],
        [
            _link(("bad", "value"), ("sum", "left")),
            _link(("good", "value"), ("sum", "right")),
            _link(("other", "value"), ("sink", "value")),
        ],
    )

    run = PipelineExecutor(runners).run(pipeline)

    assert [result.block for result in run.results] == ["bad", "good", "other", "sink", "sum"]
    assert [result.status for result in run.results] == [
        RunStatus.FAILED,
        RunStatus.SUCCEEDED,
        RunStatus.SUCCEEDED,
        RunStatus.SUCCEEDED,
        RunStatus.SKIPPED,
    ]
    assert run.results[4].error == "skipped after failure in 'bad'"
    assert run.status is RunStatus.FAILED


def test_cancellation_is_checked_between_blocks() -> None:
    calls: list[str] = []

    def produce(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append("produce")
        return {"value": 1}

    def consume(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append("consume")
        return dict(inputs)

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    runners.register("consumer", consume)
    producer, consumer = _value_blocks()
    pipeline = _wired(
        _registry(producer, consumer),
        [_instance("first", "producer"), _instance("second", "consumer")],
        [_link(("first", "value"), ("second", "value"))],
    )

    run = PipelineExecutor(runners).run(pipeline, should_cancel=lambda: "produce" in calls)

    assert calls == ["produce"]
    assert run.status is RunStatus.CANCELLED
    assert run.results[0].status is RunStatus.SUCCEEDED
    assert run.results[1].status is RunStatus.SKIPPED
    assert run.results[1].error == "cancelled"


def test_skip_reason_names_the_root_failure() -> None:
    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        raise ValueError("boom")

    runners = BlockRunnerRegistry()
    runners.register("explode", explode)
    runners.register("pass", lambda *, config, inputs: {"value": 1})

    source = BlockDefinition(
        id="explode",
        name="Explode",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    passthrough = BlockDefinition(
        id="pass",
        name="Pass",
        version="1.0.0",
        inputs=(Port(name="value", data_type=ANY),),
        outputs=(Port(name="value", data_type=ANY),),
    )

    pipeline = _wired(
        _registry(source, passthrough),
        [
            _instance("first", "explode"),
            _instance("middle", "pass"),
            _instance("last", "pass"),
        ],
        [
            _link(("first", "value"), ("middle", "value")),
            _link(("middle", "value"), ("last", "value")),
        ],
    )

    run = PipelineExecutor(runners).run(pipeline)

    assert [result.status for result in run.results] == [
        RunStatus.FAILED,
        RunStatus.SKIPPED,
        RunStatus.SKIPPED,
    ]
    assert run.results[1].error == "skipped after failure in 'first'"
    assert run.results[2].error == "skipped after failure in 'first'"


def test_later_cancellation_does_not_overwrite_a_failed_status() -> None:
    state: dict[str, bool] = {"failed": False}

    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        state["failed"] = True
        raise ValueError("boom")

    runners = BlockRunnerRegistry()
    runners.register("explode", explode)
    runners.register("consumer", lambda *, config, inputs: {})
    explode_block = BlockDefinition(
        id="explode",
        name="Explode",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    consumer = BlockDefinition(
        id="consumer",
        name="Consumer",
        version="1.0.0",
        inputs=(Port(name="value", data_type=ANY),),
    )
    pipeline = _wired(
        _registry(explode_block, consumer),
        [_instance("bad", "explode"), _instance("good", "consumer")],
        [_link(("bad", "value"), ("good", "value"))],
    )

    run = PipelineExecutor(runners).run(pipeline, should_cancel=lambda: state["failed"])

    assert run.status is RunStatus.FAILED
    assert [result.status for result in run.results] == [RunStatus.FAILED, RunStatus.SKIPPED]
    assert run.results[1].error == "cancelled"


def test_broken_output_record_does_not_fail_a_successful_runner() -> None:
    class Unrecordable:
        def as_record(self) -> dict[str, Any]:
            raise RuntimeError("cannot summarize")

    def produce(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"value": Unrecordable()}

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    producer, _ = _value_blocks()
    pipeline = _wired(_registry(producer), [_instance("only", "producer")], [])

    run = PipelineExecutor(runners).run(pipeline)

    assert run.status is RunStatus.SUCCEEDED
    assert isinstance(run.results[0].outputs["value"], Unrecordable)


def test_independent_branches_run_at_the_same_time() -> None:
    barrier = threading.Barrier(2)
    producer = BlockDefinition(
        id="producer",
        name="Producer",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )

    def run(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        barrier.wait(timeout=3)
        return {"value": config["value"]}

    runners = BlockRunnerRegistry()
    runners.register("producer", run)
    pipeline = _wired(
        _registry(producer),
        [_instance("a", "producer", {"value": 1}), _instance("b", "producer", {"value": 2})],
        [],
    )

    run_result = PipelineExecutor(runners).run(pipeline)

    assert run_result.status is RunStatus.SUCCEEDED
    assert [result.outputs["value"] for result in run_result.results] == [1, 2]


def test_results_follow_pipeline_order_when_blocks_finish_out_of_order() -> None:
    finished: list[str] = []
    fast = BlockDefinition(
        id="fast", name="Fast", version="1.0.0", outputs=(Port(name="value", data_type=ANY),)
    )
    slow = BlockDefinition(
        id="slow", name="Slow", version="1.0.0", outputs=(Port(name="value", data_type=ANY),)
    )

    def run_fast(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        finished.append("fast")
        return {"value": "fast"}

    def run_slow(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        time.sleep(0.1)
        finished.append("slow")
        return {"value": "slow"}

    runners = BlockRunnerRegistry()
    runners.register("fast", run_fast)
    runners.register("slow", run_slow)
    pipeline = _wired(
        _registry(fast, slow), [_instance("fast", "fast"), _instance("slow", "slow")], []
    )

    run_result = PipelineExecutor(runners).run(pipeline)

    assert finished == ["fast", "slow"]
    assert [result.block for result in run_result.results] == ["fast", "slow"]
    assert [result.outputs["value"] for result in run_result.results] == ["fast", "slow"]


def test_cancellation_wins_over_a_failure_in_an_inflight_block() -> None:
    started = threading.Barrier(2)
    quick_done = threading.Event()

    def quick(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        started.wait(timeout=3)  # both blocks must be in flight
        quick_done.set()
        return {}

    def slow(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        started.wait(timeout=3)
        time.sleep(0.05)  # let the executor observe the cancellation first
        raise ValueError("late boom")

    runners = BlockRunnerRegistry()
    runners.register("quick", quick)
    runners.register("slow", slow)
    quick_block = BlockDefinition(id="quick", name="Quick", version="1.0.0")
    slow_block = BlockDefinition(id="slow", name="Slow", version="1.0.0")
    pipeline = _wired(
        _registry(quick_block, slow_block),
        [_instance("q", "quick"), _instance("s", "slow")],
        [],
    )

    run = PipelineExecutor(runners).run(pipeline, should_cancel=quick_done.is_set)

    assert run.status is RunStatus.CANCELLED
    assert [result.status for result in run.results] == [
        RunStatus.SUCCEEDED,
        RunStatus.FAILED,
    ]


def test_runner_system_exit_is_a_block_failure() -> None:
    producer, _ = _value_blocks()

    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        raise SystemExit(3)

    runners = BlockRunnerRegistry()
    runners.register("producer", explode)
    executor = PipelineExecutor(runners)
    try:
        run = executor.run(_wired(_registry(producer), [_instance("only", "producer")], []))
    finally:
        executor.close()

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert "SystemExit" in (run.results[0].error or "")


def test_non_finite_outputs_are_recorded_as_null() -> None:
    producer, _ = _value_blocks()
    runners = BlockRunnerRegistry()
    runners.register("producer", lambda *, config, inputs: {"value": float("nan")})
    recorder = RunRecorder(run_id="nan-run")
    executor = PipelineExecutor(runners)
    try:
        run = executor.run(
            _wired(_registry(producer), [_instance("only", "producer")], []),
            recorder=recorder,
        )
    finally:
        executor.close()

    assert run.status is RunStatus.SUCCEEDED
    assert recorder.record.block("only").outputs == {"value": None}


def test_non_finite_viewport_is_rejected() -> None:
    with pytest.raises(ValidationError):
        PipelineDefinition.model_validate(
            {
                "name": "test",
                "blocks": [{"id": "only", "block": "source"}],
                "viewport": {"x": 0, "y": 0, "zoom": float("inf")},
            }
        )
