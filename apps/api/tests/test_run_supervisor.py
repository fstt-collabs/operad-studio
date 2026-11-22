import threading
import time
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import pytest
from sqlalchemy import delete

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import ArtifactMetadataRecord, BlockRun, PipelineRun, RunEventRecord
from operad_studio.api.run_store import RunStore
from operad_studio.blocks import (
    ANY,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus, WiredPipeline
from operad_studio.runs.models import RunRecord
from operad_studio.runs.supervisor import RunSupervisor


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_runs() -> Iterator[None]:
    with SessionLocal() as session:
        for model in (RunEventRecord, ArtifactMetadataRecord, BlockRun, PipelineRun):
            session.execute(delete(model))
        session.commit()
    yield
    with SessionLocal() as session:
        for model in (RunEventRecord, ArtifactMetadataRecord, BlockRun, PipelineRun):
            session.execute(delete(model))
        session.commit()


def _supervisor(
    runners: BlockRunnerRegistry | None = None, *, max_workers: int = 2
) -> RunSupervisor:
    return RunSupervisor(
        executor=PipelineExecutor(runners if runners is not None else builtin_runner_registry()),
        store=RunStore(),
        max_workers=max_workers,
    )


def _wait_for(
    supervisor: RunSupervisor,
    run_id: str,
    predicate: Callable[[RunRecord], bool],
    *,
    timeout: float = 5.0,
) -> RunRecord:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        record = supervisor.get(run_id)
        if record is not None and predicate(record):
            return record
        time.sleep(0.01)
    raise AssertionError(f"run {run_id} did not reach the expected state in {timeout}s")


def _finished(record: RunRecord) -> bool:
    return record.status in {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}


def _definition(
    block_id: str,
    *,
    inputs: tuple[Port, ...] = (),
    outputs: tuple[Port, ...] = (),
) -> BlockDefinition:
    return BlockDefinition(
        id=block_id,
        name=block_id.title(),
        version="1.0.0",
        inputs=inputs,
        outputs=outputs,
    )


def _registry(*definitions: BlockDefinition) -> BlockRegistry:
    registry = BlockRegistry()
    for definition in definitions:
        registry.register(definition)
    return registry


def _pipeline(
    registry: BlockRegistry,
    name: str,
    blocks: list[dict[str, Any]],
    links: list[dict[str, Any]],
) -> WiredPipeline:
    return PipelineManager(registry).parse({"name": name, "blocks": blocks, "links": links})


def _link(source: tuple[str, str], target: tuple[str, str]) -> dict[str, Any]:
    return {
        "source": {"block": source[0], "port": source[1]},
        "target": {"block": target[0], "port": target[1]},
    }


def test_start_runs_in_the_background_and_persists_progress() -> None:
    pipeline = _pipeline(
        builtin_registry(),
        "demo",
        [
            {"id": "load", "block": "source", "config": {"path": "in.csv"}},
            {
                "id": "scale",
                "block": "transform",
                "config": {"strategy": "normalize", "columns": ["a"]},
            },
            {"id": "save", "block": "sink", "config": {"path": "out.csv"}},
        ],
        [_link(("load", "data"), ("scale", "data")), _link(("scale", "data"), ("save", "data"))],
    )
    supervisor = _supervisor()
    try:
        run_id = supervisor.start(pipeline)

        record = _wait_for(supervisor, run_id, _finished)

        assert supervisor.get(run_id) is not None
        assert record.status is RunStatus.SUCCEEDED
        assert [block.status for block in record.blocks] == [RunStatus.SUCCEEDED] * 3
        kinds = [event.kind for event in supervisor.store.events(run_id)]
        assert kinds[0] == "run_started"
        assert kinds[-1] == "run_finished"
    finally:
        supervisor.shutdown()


def test_concurrent_runs_can_execute_at_the_same_time() -> None:
    barrier = threading.Barrier(2)
    definition = _definition("joint")

    def run(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        barrier.wait(timeout=3)
        return {}

    runners = BlockRunnerRegistry()
    runners.register("joint", run)
    pipeline = _pipeline(
        _registry(definition), "concurrent", [{"id": "only", "block": "joint"}], []
    )
    supervisor = _supervisor(runners, max_workers=2)
    try:
        first = supervisor.start(pipeline)
        second = supervisor.start(pipeline)

        assert _wait_for(supervisor, first, _finished).status is RunStatus.SUCCEEDED
        assert _wait_for(supervisor, second, _finished).status is RunStatus.SUCCEEDED
        assert first != second
    finally:
        supervisor.shutdown()


def test_cancel_stops_a_run_at_the_next_block_boundary() -> None:
    release = threading.Event()
    calls: list[str] = []
    value_port = Port(name="value", data_type=ANY)
    hold = _definition("hold", outputs=(value_port,))
    after = _definition("after", inputs=(value_port,))

    def run_hold(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append("hold")
        release.wait(timeout=5)
        return {"value": 1}

    def run_after(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        calls.append("after")
        return dict(inputs)

    runners = BlockRunnerRegistry()
    runners.register("hold", run_hold)
    runners.register("after", run_after)
    pipeline = _pipeline(
        _registry(hold, after),
        "cancellable",
        [{"id": "first", "block": "hold"}, {"id": "second", "block": "after"}],
        [_link(("first", "value"), ("second", "value"))],
    )
    supervisor = _supervisor(runners, max_workers=1)
    try:
        run_id = supervisor.start(pipeline)
        _wait_for(
            supervisor,
            run_id,
            lambda record: record.block("first").status is RunStatus.RUNNING,
        )

        assert supervisor.cancel(run_id) is True
        release.set()
        record = _wait_for(supervisor, run_id, _finished)

        assert record.status is RunStatus.CANCELLED
        assert record.block("first").status is RunStatus.SUCCEEDED
        assert record.block("second").status is RunStatus.SKIPPED
        assert record.block("second").error == "cancelled"
        assert calls == ["hold"]
        assert supervisor.cancel(run_id) is False
    finally:
        release.set()
        supervisor.shutdown(wait=True)


def test_cancel_rejects_unknown_runs() -> None:
    supervisor = _supervisor()
    try:
        assert supervisor.cancel("never-started") is False
    finally:
        supervisor.shutdown()
