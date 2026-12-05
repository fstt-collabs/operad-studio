import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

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
from operad_studio.runs import (
    BlockFailed,
    BlockSkipped,
    BlockSucceeded,
    LogEmitted,
    RunEvent,
    RunFinished,
    RunRecorder,
    new_run_id,
)


def _wired(
    registry: BlockRegistry, blocks: list[dict[str, Any]], links: list[dict[str, Any]]
) -> WiredPipeline:
    return PipelineManager(registry).parse({"name": "test", "blocks": blocks, "links": links})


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


def _value_definitions() -> BlockRegistry:
    registry = BlockRegistry()
    for definition in _value_blocks():
        registry.register(definition)
    return registry


def _link(source: tuple[str, str], target: tuple[str, str]) -> dict[str, Any]:
    return {
        "source": {"block": source[0], "port": source[1]},
        "target": {"block": target[0], "port": target[1]},
    }


def _pipeline(blocks: list[dict[str, Any]], links: list[dict[str, Any]]) -> WiredPipeline:
    return _wired(builtin_registry(), blocks, links)


def test_recorder_publishes_immutable_snapshots_to_observers() -> None:
    events: list[RunEvent] = []
    recorder = RunRecorder(run_id="run-1", observers=[events.append])

    recorder.start_run("test", ["only"])
    started = recorder.record
    assert started.id == "run-1"
    assert started.status is RunStatus.RUNNING
    assert started.started_at is not None
    assert [block.status for block in started.blocks] == [RunStatus.PENDING]

    recorder.start_block("only")
    recorder.log("run note")
    recorder.log("working", block="only")
    recorder.finish_block("only", status=RunStatus.SUCCEEDED, outputs={"value": 1})
    recorder.finish_run(RunStatus.SUCCEEDED)

    assert [event.kind for event in events] == [
        "run_started",
        "block_started",
        "log",
        "log",
        "block_succeeded",
        "run_finished",
    ]
    assert isinstance(events[2], LogEmitted) and events[2].block is None
    assert isinstance(events[3], LogEmitted) and events[3].block == "only"
    assert isinstance(events[4], BlockSucceeded) and events[4].outputs == {"value": 1}
    assert isinstance(events[5], RunFinished) and events[5].status is RunStatus.SUCCEEDED

    record = recorder.record
    assert record.status is RunStatus.SUCCEEDED
    assert record.finished_at is not None
    assert record.duration is not None and record.duration.total_seconds() >= 0
    assert record.block("only").status is RunStatus.SUCCEEDED
    assert record.block("only").outputs == {"value": 1}
    assert [entry.message for entry in record.logs] == ["run note"]
    assert [entry.message for entry in record.block("only").logs] == ["working"]
    assert record.block("only").duration is not None
    assert started.blocks[0].status is RunStatus.PENDING  # earlier snapshot did not change


def test_run_ids_are_unique_and_subscriptions_start_when_added() -> None:
    assert new_run_id() != new_run_id()

    recorder = RunRecorder(run_id="fixed")
    recorder.start_run("test", [])
    later: list[RunEvent] = []
    recorder.subscribe(later.append)
    recorder.finish_run(RunStatus.SUCCEEDED)

    assert recorder.run_id == "fixed"
    assert [event.kind for event in later] == ["run_finished"]


def test_executor_reports_progress_for_every_block() -> None:
    events: list[RunEvent] = []
    recorder = RunRecorder(observers=[events.append])
    pipeline = _pipeline(
        [
            {"id": "load", "block": "source", "config": {"path": "in.csv"}},
            {"id": "save", "block": "sink", "config": {"path": "out.csv"}},
        ],
        [_link(("load", "data"), ("save", "data"))],
    )

    run = PipelineExecutor(builtin_runner_registry()).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.SUCCEEDED
    assert [event.kind for event in events] == [
        "run_started",
        "block_started",
        "block_succeeded",
        "block_started",
        "block_succeeded",
        "run_finished",
    ]
    assert [getattr(event, "block", None) for event in events[1:5]] == [
        "load",
        "load",
        "save",
        "save",
    ]
    record = recorder.record
    assert [block.status for block in record.blocks] == [RunStatus.SUCCEEDED] * 2
    assert record.blocks[0].outputs == {"data": {"path": "in.csv"}}
    assert record.blocks[1].outputs == {}
    assert events[0].run_id == recorder.run_id


def test_runner_log_callback_is_bound_to_its_block() -> None:
    seen: list[RunEvent] = []

    def produce(
        *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: Callable[[str], None]
    ) -> Mapping[str, Any]:
        assert [event.kind for event in seen] == ["run_started", "block_started"]
        log("loading data")
        assert [event.kind for event in seen] == ["run_started", "block_started", "log"]
        return {"value": config["value"]}

    def consume(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {}

    runners = BlockRunnerRegistry()
    runners.register("producer", produce)
    runners.register("consumer", consume)
    pipeline = _wired(
        _value_definitions(),
        [
            {"id": "first", "block": "producer", "config": {"value": 7}},
            {"id": "second", "block": "consumer"},
        ],
        [_link(("first", "value"), ("second", "value"))],
    )
    recorder = RunRecorder(observers=[seen.append])

    run = PipelineExecutor(runners).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.SUCCEEDED
    assert [event.kind for event in seen] == [
        "run_started",
        "block_started",
        "log",
        "block_succeeded",
        "block_started",
        "block_succeeded",
        "run_finished",
    ]
    assert recorder.record.block("first").logs[0].message == "loading data"
    assert recorder.record.block("first").logs[0].block == "first"
    assert recorder.record.block("second").logs == ()


def test_failures_and_skips_are_recorded() -> None:
    def explode(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        raise ValueError("bad config")

    def passthrough(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return dict(inputs)

    runners = BlockRunnerRegistry()
    runners.register("producer", explode)
    runners.register("consumer", passthrough)
    pipeline = _wired(
        _value_definitions(),
        [{"id": "first", "block": "producer"}, {"id": "second", "block": "consumer"}],
        [_link(("first", "value"), ("second", "value"))],
    )
    events: list[RunEvent] = []
    recorder = RunRecorder(observers=[events.append])

    run = PipelineExecutor(runners).run(pipeline, recorder=recorder)

    assert run.status is RunStatus.FAILED
    assert [event.kind for event in events] == [
        "run_started",
        "block_started",
        "log",
        "block_failed",
        "block_skipped",
        "run_finished",
    ]
    log = events[2]
    assert isinstance(log, LogEmitted) and log.block == "first"
    assert "Traceback (most recent call last)" in log.message
    assert "ValueError: bad config" in log.message
    failure = events[3]
    assert isinstance(failure, BlockFailed) and failure.error == "ValueError: bad config"
    assert failure.issue is not None
    assert failure.issue.code == "block_execution_failed"
    assert failure.issue.block == "first"
    assert isinstance(events[4], BlockSkipped) and "first" in events[4].reason
    record = recorder.record
    assert record.status is RunStatus.FAILED
    assert record.block("first").error == "ValueError: bad config"
    assert record.block("second").error == "skipped after failure in 'first'"
    assert record.block("second").started_at is None


def test_recorder_keeps_every_event_from_concurrent_blocks() -> None:
    events: list[RunEvent] = []
    recorder = RunRecorder(observers=[events.append])
    recorder.start_run("concurrent", ["a", "b"])

    def emit(block: str) -> None:
        for index in range(50):
            recorder.log(f"{block}-{index}", block=block)

    threads = [threading.Thread(target=emit, args=(block,)) for block in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    logs = [event for event in events if isinstance(event, LogEmitted)]
    assert len(logs) == 100
    assert len(recorder.record.block("a").logs) == 50
    assert len(recorder.record.block("b").logs) == 50
    recorder.finish_run(RunStatus.SUCCEEDED)
    assert events[-1].kind == "run_finished"


def test_finish_block_keeps_a_log_published_by_another_thread() -> None:
    log_entered = threading.Event()
    release_log = threading.Event()

    def observer(event: RunEvent) -> None:
        if isinstance(event, LogEmitted):
            log_entered.set()
            assert release_log.wait(timeout=5)

    recorder = RunRecorder(observers=[observer])
    recorder.start_run("race", ["a"])
    recorder.start_block("a")

    log_thread = threading.Thread(target=lambda: recorder.log("kept", block="a"))
    log_thread.start()
    assert log_entered.wait(timeout=5)

    finish_thread = threading.Thread(
        target=lambda: recorder.finish_block("a", status=RunStatus.SUCCEEDED, outputs={"value": 1})
    )
    finish_thread.start()
    # Let the finish thread compute its update and wait on the recorder lock.
    time.sleep(0.05)
    release_log.set()
    log_thread.join(timeout=5)
    finish_thread.join(timeout=5)

    block = recorder.record.block("a")
    assert [entry.message for entry in block.logs] == ["kept"]
    assert block.status is RunStatus.SUCCEEDED
    assert block.outputs == {"value": 1}
