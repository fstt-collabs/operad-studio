import os
import time
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy import delete

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    PipelineRun,
    Project,
    RunEventRecord,
)
from operad_studio.api.run_store import RunStore
from operad_studio.artifacts.errors import ArtifactNotFoundError
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ANY,
    ARTIFACT,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus, WiredPipeline
from operad_studio.runs.events import RunFinished
from operad_studio.runs.models import RunRecord
from operad_studio.runs.pipeline_process import PipelineProcessCall, PipelineProcessSpec
from operad_studio.runs.pipeline_process import start_pipeline as spawn_pipeline
from operad_studio.runs.supervisor import RunSupervisor, _ActiveRun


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


class _RunnerFactory:
    """A picklable registry factory, so a spawned child can build runners."""

    def __init__(self, runners: tuple[tuple[str, Callable[..., Mapping[str, Any]]], ...]) -> None:
        self._runners = runners

    def __call__(self) -> BlockRunnerRegistry:
        registry = BlockRunnerRegistry()
        for block_id, runner in self._runners:
            registry.register(block_id, runner)
        return registry


def _runner_factory(
    *runners: tuple[str, Callable[..., Mapping[str, Any]]],
) -> _RunnerFactory:
    return _RunnerFactory(runners)


def _broken_registry() -> BlockRunnerRegistry:
    raise RuntimeError("registry initialization failed")


class _NoopCall:
    """A worker handle whose cancellation was already requested."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def cancel(self) -> bool:
        return False


class _FirstCall(_NoopCall):
    """A worker handle that accepts the first cancellation request."""

    def cancel(self) -> bool:
        return True


def _pid_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Module-level runner so a spawned process can import it."""
    return {"value": os.getpid()}


def _stuck_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Signal that the worker started, then keep it busy for a long time."""
    Path(config["marker"]).write_text("started")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.05)
    return {"value": 1}


def _pass_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return dict(inputs)


def _artifact_stuck_runner(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
) -> Mapping[str, Any]:
    """Emit a complete artifact, then stay busy so the run must be killed."""
    ref = context.emit_artifact(b"fitted model", kind="sklearn.model")
    Path(config["marker"]).write_text(ref.id)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.05)
    return {"value": 1}


def _rendezvous_runner(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any]
) -> Mapping[str, Any]:
    """Wait for another isolated run to appear, proving processes overlap."""
    Path(config["marker"]).write_text("ready")
    # Spawned workers import the whole block registry before running, which can
    # take several seconds on a loaded machine. Give the peer time to start.
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and not Path(config["peer"]).exists():
        time.sleep(0.01)
    return {"value": Path(config["peer"]).exists()}


def _supervisor(
    runners: BlockRunnerRegistry | None = None,
    *,
    max_workers: int = 2,
    isolate: bool = True,
    registry_factory: Callable[[], BlockRunnerRegistry] | None = None,
    context: BlockContext | None = None,
) -> RunSupervisor:
    return RunSupervisor(
        executor=PipelineExecutor(runners if runners is not None else builtin_runner_registry()),
        store=RunStore(),
        context=context,
        max_workers=max_workers,
        isolate=isolate,
        registry_factory=registry_factory or builtin_runner_registry,
    )


def _wait_for(
    supervisor: RunSupervisor,
    run_id: str,
    predicate: Callable[[RunRecord], bool],
    *,
    timeout: float = 30.0,
) -> RunRecord:
    # A spawned worker imports the full block registry, including torch, before
    # it can report any progress. Ten seconds is too tight on a loaded machine.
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
        supervisor.shutdown(wait=True)


def test_isolated_runs_use_a_separate_process() -> None:
    pipeline = _pipeline(
        _registry(_definition("probe", outputs=(Port(name="value", data_type=ANY),))),
        "probe",
        [{"id": "only", "block": "probe"}],
        [],
    )
    supervisor = _supervisor(registry_factory=_runner_factory(("probe", _pid_runner)))
    try:
        run_id = supervisor.start(pipeline)
        record = _wait_for(supervisor, run_id, _finished)

        assert record.status is RunStatus.SUCCEEDED
        assert record.block("only").outputs["value"] != os.getpid()
    finally:
        supervisor.shutdown(wait=True)


def test_concurrent_runs_can_execute_at_the_same_time(tmp_path: Path) -> None:
    first_marker = tmp_path / "first"
    second_marker = tmp_path / "second"
    definition = _definition("joint", outputs=(Port(name="value", data_type=ANY),))

    def make_pipeline(marker: Path, peer: Path) -> WiredPipeline:
        return _pipeline(
            _registry(definition),
            "concurrent",
            [
                {
                    "id": "only",
                    "block": "joint",
                    "config": {"marker": str(marker), "peer": str(peer)},
                }
            ],
            [],
        )

    supervisor = _supervisor(
        max_workers=2,
        registry_factory=_runner_factory(("joint", _rendezvous_runner)),
    )
    try:
        first = supervisor.start(make_pipeline(first_marker, second_marker))
        second = supervisor.start(make_pipeline(second_marker, first_marker))

        first_record = _wait_for(supervisor, first, _finished)
        second_record = _wait_for(supervisor, second, _finished)
        assert first_record.status is RunStatus.SUCCEEDED
        assert second_record.status is RunStatus.SUCCEEDED
        # Both workers had to see the other's marker: the runs really overlapped.
        assert first_record.block("only").outputs["value"] is True
        assert second_record.block("only").outputs["value"] is True
    finally:
        supervisor.shutdown(wait=True)


@pytest.mark.parametrize("shutdown", [False, True])
def test_waiting_runs_do_not_spawn_until_capacity_is_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shutdown: bool
) -> None:
    launched: list[str] = []

    def track_launch(spec: PipelineProcessSpec) -> PipelineProcessCall:
        launched.append(spec.run_id)
        return spawn_pipeline(spec)

    monkeypatch.setattr("operad_studio.runs.supervisor.start_pipeline", track_launch)
    registry = _registry(
        _definition("hold", outputs=(Port(name="value", data_type=ANY),)),
        _definition("quick", outputs=(Port(name="value", data_type=ANY),)),
    )
    stuck = _pipeline(
        registry,
        "stuck",
        [
            {"id": "first", "block": "hold", "config": {"marker": str(tmp_path / "started")}},
            {"id": "second", "block": "quick"},
        ],
        [],
    )
    quick = _pipeline(registry, "quick", [{"id": "only", "block": "quick"}], [])
    supervisor = _supervisor(
        max_workers=1,
        registry_factory=_runner_factory(("hold", _stuck_runner), ("quick", _pid_runner)),
    )
    try:
        running = supervisor.start(stuck)
        active = _wait_for(
            supervisor, running, lambda record: record.block("first").status is RunStatus.RUNNING
        )
        assert active.block("second").status is RunStatus.PENDING
        waiting = supervisor.start(quick)
        next_run = supervisor.start(quick)
        assert launched == [running]
        pending = supervisor.get(waiting)
        assert pending is not None and pending.status is RunStatus.PENDING
        assert pending.started_at is None

        if shutdown:
            supervisor.shutdown(wait=True)
            assert launched == [running]
            assert _wait_for(supervisor, next_run, _finished).status is RunStatus.CANCELLED
        else:
            assert supervisor.cancel(waiting)
            assert not supervisor.cancel(waiting)
            assert supervisor.cancel(running)
            assert _wait_for(supervisor, next_run, _finished).status is RunStatus.SUCCEEDED
            assert launched == [running, next_run]

        cancelled = _wait_for(supervisor, waiting, _finished)
        assert cancelled.status is RunStatus.CANCELLED
        assert cancelled.started_at is None
        assert cancelled.block("only").status is RunStatus.SKIPPED
    finally:
        supervisor.shutdown(wait=True)


def test_cancel_kills_a_run_that_is_still_working(tmp_path: Path) -> None:
    marker = tmp_path / "started"
    value_port = Port(name="value", data_type=ANY)
    hold = _definition("hold", outputs=(value_port,))
    after = _definition("after", inputs=(value_port,))
    pipeline = _pipeline(
        _registry(hold, after),
        "cancellable",
        [
            {"id": "first", "block": "hold", "config": {"marker": str(marker)}},
            {"id": "second", "block": "after"},
        ],
        [_link(("first", "value"), ("second", "value"))],
    )
    supervisor = _supervisor(
        registry_factory=_runner_factory(
            ("hold", _stuck_runner),
            ("after", _pass_runner),
        )
    )
    try:
        run_id = supervisor.start(pipeline)
        _wait_for(
            supervisor,
            run_id,
            lambda record: record.block("first").status is RunStatus.RUNNING,
        )
        assert marker.exists()

        assert supervisor.cancel(run_id) is True
        record = _wait_for(supervisor, run_id, _finished)

        assert record.status is RunStatus.CANCELLED
        assert record.block("first").status is RunStatus.CANCELLED
        assert record.block("first").error == "Run cancelled by user"
        assert record.block("second").status is RunStatus.SKIPPED
        assert record.block("second").error == "Run cancelled by user"
        assert supervisor.cancel(run_id) is False
    finally:
        supervisor.shutdown(wait=True)


def test_cancel_discards_artifacts_from_the_killed_run(tmp_path: Path) -> None:
    marker = tmp_path / "artifact-id"
    pipeline = _pipeline(
        _registry(_definition("emit", outputs=(Port(name="model_file", data_type=ARTIFACT),))),
        "artifact-run",
        [{"id": "only", "block": "emit", "config": {"marker": str(marker)}}],
        [],
    )
    artifacts = ArtifactStore(root=get_paths().artifacts, session_factory=SessionLocal)
    supervisor = _supervisor(
        registry_factory=_runner_factory(("emit", _artifact_stuck_runner)),
        context=BlockContext(run_id="", artifacts=artifacts),
    )
    try:
        run_id = supervisor.start(pipeline)
        deadline = time.monotonic() + 30
        artifact_id = ""
        while time.monotonic() < deadline:
            if marker.exists():
                # The child creates the file before writing the id into it.
                artifact_id = marker.read_text()
                if artifact_id:
                    break
            time.sleep(0.01)
        assert artifact_id
        artifacts.get_metadata(artifact_id)

        assert supervisor.cancel(run_id) is True
        assert _wait_for(supervisor, run_id, _finished).status is RunStatus.CANCELLED

        # The watcher can finalize the run before its artifact cleanup finishes.
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                artifacts.get_metadata(artifact_id)
            except ArtifactNotFoundError:
                break
            time.sleep(0.01)
        else:
            pytest.fail(f"artifact {artifact_id} was not discarded")
    finally:
        supervisor.shutdown(wait=True)


def test_cancelling_one_run_leaves_another_running(tmp_path: Path) -> None:
    marker = tmp_path / "started"
    hold = _definition("hold", outputs=(Port(name="value", data_type=ANY),))
    quick = _definition("quick", outputs=(Port(name="value", data_type=ANY),))
    stuck = _pipeline(
        _registry(hold),
        "stuck",
        [{"id": "only", "block": "hold", "config": {"marker": str(marker)}}],
        [],
    )
    fine = _pipeline(
        _registry(quick),
        "fine",
        [{"id": "only", "block": "quick"}],
        [],
    )
    supervisor = _supervisor(
        max_workers=2,
        registry_factory=_runner_factory(
            ("hold", _stuck_runner),
            ("quick", _pid_runner),
        ),
    )
    try:
        stuck_id = supervisor.start(stuck)
        fine_id = supervisor.start(fine)
        _wait_for(
            supervisor,
            stuck_id,
            lambda record: record.block("only").status is RunStatus.RUNNING,
        )

        assert supervisor.cancel(stuck_id) is True

        assert _wait_for(supervisor, stuck_id, _finished).status is RunStatus.CANCELLED
        assert _wait_for(supervisor, fine_id, _finished).status is RunStatus.SUCCEEDED
    finally:
        supervisor.shutdown(wait=True)


@pytest.mark.parametrize("launch_failure", [False, True])
def test_worker_failure_keeps_the_traceback(
    monkeypatch: pytest.MonkeyPatch, launch_failure: bool
) -> None:
    pipeline = _pipeline(
        _registry(_definition("local", outputs=(Port(name="value", data_type=ANY),))),
        "local",
        [{"id": "only", "block": "local"}],
        [],
    )
    if launch_failure:

        def fail_to_launch(_spec: PipelineProcessSpec) -> None:
            raise OSError("could not launch worker")

        monkeypatch.setattr("operad_studio.runs.supervisor.start_pipeline", fail_to_launch)
    supervisor = _supervisor(registry_factory=_broken_registry)
    try:
        run_id = supervisor.start(pipeline)
        record = _wait_for(supervisor, run_id, _finished, timeout=60)

        assert record.status is RunStatus.FAILED
        assert record.block("only").status is RunStatus.SKIPPED
        traceback = record.logs[-1].message
        if launch_failure:
            assert "in fail_to_launch" in traceback
            assert "OSError: could not launch worker" in traceback
        else:
            assert "in _broken_registry" in traceback
            assert "RuntimeError: registry initialization failed" in traceback
        finished = supervisor.store.events(run_id)[-1]
        assert isinstance(finished, RunFinished)
        assert finished.issue is not None
        assert finished.issue.code == "run_worker_failed"
        assert finished.issue.block is None
    finally:
        supervisor.shutdown(wait=True)


def test_in_process_runs_accept_custom_runners() -> None:
    pipeline = _pipeline(
        _registry(_definition("local", outputs=(Port(name="value", data_type=ANY),))),
        "local",
        [{"id": "only", "block": "local"}],
        [],
    )
    runners = BlockRunnerRegistry()
    runners.register("local", lambda *, config, inputs: {"value": 7})
    supervisor = _supervisor(runners, isolate=False)
    try:
        run_id = supervisor.start(pipeline)

        record = _wait_for(supervisor, run_id, _finished)

        assert record.status is RunStatus.SUCCEEDED
        assert record.block("only").outputs == {"value": 7}
    finally:
        supervisor.shutdown(wait=True)


def test_cancel_rejects_unknown_runs() -> None:
    supervisor = _supervisor()
    try:
        assert supervisor.cancel("never-started") is False
    finally:
        supervisor.shutdown(wait=True)


def test_cancel_neither_discards_nor_reports_a_run_the_watcher_finalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _WorkerAlreadyFinished:
        def get(self, run_id: str) -> RunRecord:
            return RunRecord(id=run_id, status=RunStatus.RUNNING)

        def finalize_cancelled(self, run_id: str) -> bool:
            return False

    supervisor = _supervisor()
    monkeypatch.setattr(supervisor, "_store", _WorkerAlreadyFinished())
    discarded: list[str] = []
    monkeypatch.setattr(supervisor, "_discard_artifacts", discarded.append)
    active = _ActiveRun(
        future=Future[None](), call=cast(PipelineProcessCall, _NoopCall("won-by-worker"))
    )
    supervisor._active["won-by-worker"] = active

    assert supervisor.cancel("won-by-worker") is False
    assert discarded == []


def test_cancel_reports_success_when_the_watcher_finalizes_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _WatcherWon:
        def __init__(self) -> None:
            self.lookups = 0

        def get(self, run_id: str) -> RunRecord:
            self.lookups += 1
            status = RunStatus.RUNNING if self.lookups == 1 else RunStatus.CANCELLED
            return RunRecord(id=run_id, status=status)

        def finalize_cancelled(self, run_id: str) -> bool:
            return False

    supervisor = _supervisor()
    monkeypatch.setattr(supervisor, "_store", _WatcherWon())
    discarded: list[str] = []
    monkeypatch.setattr(supervisor, "_discard_artifacts", discarded.append)
    supervisor._active["watcher-won"] = _ActiveRun(
        future=Future[None](), call=cast(PipelineProcessCall, _FirstCall("watcher-won"))
    )

    assert supervisor.cancel("watcher-won") is True
    assert discarded == []


def test_shutdown_discards_only_runs_it_finalizes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Store:
        def finalize_cancelled(self, run_id: str) -> bool:
            return run_id == "claimed"

    supervisor = _supervisor()
    monkeypatch.setattr(supervisor, "_store", _Store())
    discarded: list[str] = []
    monkeypatch.setattr(supervisor, "_discard_artifacts", discarded.append)
    for run_id in ("claimed", "won-by-worker"):
        supervisor._active[run_id] = _ActiveRun(
            future=Future[None](), call=cast(PipelineProcessCall, _NoopCall(run_id))
        )

    supervisor.shutdown(wait=False)

    assert discarded == ["claimed"]


def test_start_links_run_to_the_context_project() -> None:
    with SessionLocal() as session:
        session.add(Project(id="ctx-project", name="Context", created_at=datetime.now(UTC)))
        session.commit()
    pipeline = _pipeline(
        _registry(_definition("local", outputs=(Port(name="value", data_type=ANY),))),
        "local",
        [{"id": "only", "block": "local"}],
        [],
    )
    runners = BlockRunnerRegistry()
    runners.register("local", lambda *, config, inputs: {"value": 7})
    supervisor = _supervisor(
        runners,
        isolate=False,
        context=BlockContext(run_id="", project_id="ctx-project"),
    )
    try:
        run_id = supervisor.start(pipeline)

        record = _wait_for(supervisor, run_id, _finished)

        assert record.project_id == "ctx-project"
        assert [s.id for s in supervisor.store.list_summaries(project_id="ctx-project")] == [run_id]
    finally:
        supervisor.shutdown(wait=True)
