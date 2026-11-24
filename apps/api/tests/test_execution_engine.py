import os
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ANY,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Dataset,
    Port,
    as_dataset,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus, WiredPipeline
from operad_studio.pipelines.handoff import ArtifactValue, pack, unpack
from operad_studio.runs import RunRecorder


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
    pipeline = _wired(builtin_registry(), [_instance("load", "source")], [])

    run = PipelineExecutor(BlockRunnerRegistry()).run(pipeline)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert "UnknownRunnerError" in str(run.results[0].error)
    assert "source" in str(run.results[0].error)


@pytest.mark.parametrize(
    ("produced", "expected"),
    [
        (42, "instead of a mapping"),
        ({}, "did not produce output(s): value"),
    ],
)
def test_invalid_runner_outputs_are_reported(produced: Any, expected: str) -> None:
    def bad_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Any:
        return produced

    runners = BlockRunnerRegistry()
    runners.register("producer", bad_runner)
    producer, _ = _value_blocks()
    pipeline = _wired(_registry(producer), [_instance("only", "producer")], [])

    run = PipelineExecutor(runners).run(pipeline)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert expected in str(run.results[0].error)


def test_failed_config_validation_is_reported_per_block() -> None:
    pipeline = _wired(builtin_registry(), [_instance("load", "source", {})], [])

    run = PipelineExecutor(builtin_runner_registry()).run(pipeline)

    assert run.status is RunStatus.FAILED
    assert run.results[0].status is RunStatus.FAILED
    assert "ValidationError" in str(run.results[0].error)


def test_cancellation_before_a_block_skips_all_blocks() -> None:
    pipeline = _wired(builtin_registry(), [_instance("load", "source")], [])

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


def _process_pid(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Module-level runner so a spawned process can import it."""
    return {"value": os.getpid()}


def _process_log(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: Callable[[str], None]
) -> Mapping[str, Any]:
    """Module-level process runner that also emits a log line."""
    log("from worker")
    return {"value": 1}


def _process_stuck(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Module-level runner that signals it started, then runs for a long time."""
    Path(config["marker"]).write_text("started")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.05)
    return {"value": 1}


def _process_dataset(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: Callable[[str], None]
) -> Mapping[str, Any]:
    """Module-level process runner that consumes an artifact-backed dataset."""
    frame = as_dataset(inputs["data"]).frame
    log(f"rows={len(frame)}")
    return {"value": len(frame)}


def _process_definition(block_id: str) -> BlockDefinition:
    return BlockDefinition(
        id=block_id,
        name=block_id.title(),
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
        execution="process",
    )


def test_thread_block_can_check_cancellation() -> None:
    started = threading.Event()
    cancel = threading.Event()
    definition = BlockDefinition(
        id="cooperative",
        name="Cooperative",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )

    def run(
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        should_cancel: Callable[[], bool],
    ) -> Mapping[str, Any]:
        started.set()
        while not should_cancel():
            time.sleep(0.01)
        return {"value": 1}

    def stopper() -> None:
        assert started.wait(timeout=5)
        cancel.set()

    runners = BlockRunnerRegistry()
    runners.register("cooperative", run)
    pipeline = _wired(_registry(definition), [_instance("only", "cooperative")], [])
    watcher = threading.Thread(target=stopper)
    watcher.start()
    try:
        run_result = PipelineExecutor(runners).run(pipeline, should_cancel=cancel.is_set)
    finally:
        watcher.join(timeout=5)

    assert run_result.status is RunStatus.CANCELLED
    assert run_result.results[0].outputs == {"value": 1}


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


def test_process_block_runs_in_a_worker_process() -> None:
    runners = BlockRunnerRegistry()
    runners.register("probe", _process_pid)
    pipeline = _wired(_registry(_process_definition("probe")), [_instance("probe", "probe")], [])
    executor = PipelineExecutor(runners)
    try:
        run_result = executor.run(pipeline)
    finally:
        executor.close()

    assert run_result.status is RunStatus.SUCCEEDED
    assert run_result.results[0].outputs["value"] != os.getpid()


def test_cancel_terminates_a_running_process_block(tmp_path: Path) -> None:
    marker = tmp_path / "started"
    runners = BlockRunnerRegistry()
    runners.register("stuck", _process_stuck)
    pipeline = _wired(
        _registry(_process_definition("stuck")),
        [_instance("stuck", "stuck", {"marker": str(marker)})],
        [],
    )
    executor = PipelineExecutor(runners)
    try:
        run_result = executor.run(pipeline, should_cancel=lambda: marker.exists())
    finally:
        executor.close()

    assert run_result.status is RunStatus.CANCELLED
    assert run_result.results[0].status is RunStatus.CANCELLED
    assert run_result.results[0].error == "cancelled"


def test_process_block_logs_are_replayed_with_block_attribution() -> None:
    runners = BlockRunnerRegistry()
    runners.register("probe", _process_log)
    pipeline = _wired(_registry(_process_definition("probe")), [_instance("probe", "probe")], [])
    recorder = RunRecorder()
    executor = PipelineExecutor(runners)
    try:
        run_result = executor.run(pipeline, recorder=recorder)
    finally:
        executor.close()

    assert run_result.status is RunStatus.SUCCEEDED
    assert [entry.message for entry in recorder.record.block("probe").logs] == ["from worker"]
    assert recorder.record.block("probe").logs[0].block == "probe"


def test_process_block_receives_large_values_by_artifact_id(tmp_path: Any) -> None:
    producer = BlockDefinition(
        id="producer",
        name="Producer",
        version="1.0.0",
        outputs=(Port(name="data", data_type=ANY),),
    )
    consumer = BlockDefinition(
        id="consumer",
        name="Consumer",
        version="1.0.0",
        inputs=(Port(name="data", data_type=ANY),),
        outputs=(Port(name="value", data_type=ANY),),
        execution="process",
    )

    def produce(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"data": Dataset(pd.DataFrame({"value": [1, 2, 3]}))}

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    runners.register("consumer", _process_dataset)
    pipeline = _wired(
        _registry(producer, consumer),
        [_instance("source", "producer"), _instance("sink", "consumer")],
        [_link(("source", "data"), ("sink", "data"))],
    )
    artifacts = ArtifactStore(root=tmp_path)
    context = BlockContext(run_id="handoff-run", artifacts=artifacts)
    recorder = RunRecorder()
    executor = PipelineExecutor(runners)
    try:
        run_result = executor.run(pipeline, context=context, recorder=recorder)
    finally:
        executor.close()

    assert run_result.status is RunStatus.SUCCEEDED
    assert run_result.results[1].outputs["value"] == 3
    assert [entry.message for entry in recorder.record.block("sink").logs] == ["rows=3"]
    assert not (tmp_path / "handoff" / "handoff-run").exists()


def test_pack_and_unpack_carry_live_values_by_artifact_id(tmp_path: Any) -> None:
    artifacts = ArtifactStore(root=tmp_path)
    dataset = Dataset(pd.DataFrame({"value": [1, 2]}))

    carried = pack(dataset, artifacts=artifacts, block="producer", run="run-1")

    assert isinstance(carried, ArtifactValue)
    assert artifacts.get_metadata(carried.ref).kind == "handoff.dataset"
    restored = unpack(carried, artifacts=artifacts)
    assert isinstance(restored, Dataset)
    pd.testing.assert_frame_equal(restored.frame, dataset.frame)
    assert unpack(Dataset(pd.DataFrame({"value": [3]})), artifacts=None).frame.iloc[0, 0] == 3
