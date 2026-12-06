import threading
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    PipelineRun,
    Project,
    RunEventRecord,
)
from operad_studio.api.run_store import RunStore
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import RunStatus
from operad_studio.runs import (
    BlockRunRecord,
    BlockStarted,
    LogEmitted,
    RunFinished,
    RunRecord,
    RunRecorder,
    RunStarted,
)


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_runs() -> Iterator[None]:
    with SessionLocal() as session:
        for model in (RunEventRecord, ArtifactMetadataRecord, BlockRun, PipelineRun, Project):
            session.execute(delete(model))
        session.commit()
    yield
    with SessionLocal() as session:
        for model in (RunEventRecord, ArtifactMetadataRecord, BlockRun, PipelineRun, Project):
            session.execute(delete(model))
        session.commit()


def _record(session: Session, run_id: str) -> PipelineRun | None:
    return session.get(PipelineRun, run_id)


def _record_run(recorder: RunRecorder, store: RunStore) -> None:
    recorder.start_run("demo", ["first", "second"])
    recorder.start_block("first")
    recorder.log("working", block="first")
    recorder.finish_block("first", status=RunStatus.SUCCEEDED, outputs={"value": 1})
    recorder.finish_block("second", status=RunStatus.SKIPPED, error="cancelled")
    recorder.finish_run(RunStatus.CANCELLED)


def test_store_persists_events_blocks_and_logs() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="run-store-1")
    recorder.subscribe(store.observer(recorder))
    store.create_run(recorder.run_id, "demo", ["first", "second"])

    _record_run(recorder, store)

    record = store.get(recorder.run_id)
    assert record is not None
    assert record.id == recorder.run_id
    assert record.pipeline == "demo"
    assert record.status is RunStatus.CANCELLED
    assert record.started_at is not None and record.finished_at is not None
    assert [block.status for block in record.blocks] == [RunStatus.SUCCEEDED, RunStatus.SKIPPED]
    assert record.block("first").outputs == {"value": 1}
    assert record.block("second").error == "cancelled"
    assert [entry.message for entry in record.block("first").logs] == ["working"]
    assert [event.kind for event in store.events(recorder.run_id)] == [
        "run_started",
        "block_started",
        "log",
        "block_succeeded",
        "block_skipped",
        "run_finished",
    ]
    with SessionLocal() as session:
        assert len(session.scalars(select(RunEventRecord)).all()) == 6
        run = _record(session, recorder.run_id)
        assert run is not None and run.status is RunStatus.CANCELLED


def test_store_round_trips_named_metrics_and_unavailable_values() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="run-metrics")
    recorder.subscribe(store.observer(recorder))
    store.create_run(recorder.run_id, "demo", ["evaluate"])

    recorder.start_run("demo", ["evaluate"])
    recorder.start_block("evaluate")
    recorder.finish_block(
        "evaluate",
        status=RunStatus.SUCCEEDED,
        outputs={"metrics": {"kind": "metrics", "values": {"accuracy": 0.9, "roc_auc": None}}},
    )
    recorder.finish_run(RunStatus.SUCCEEDED)

    restored = store.get(recorder.run_id)

    assert restored is not None
    assert restored.block("evaluate").outputs["metrics"] == {
        "kind": "metrics",
        "values": {"accuracy": 0.9, "roc_auc": None},
    }


def test_persist_ignores_events_from_an_unknown_run() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="missing")
    recorder.subscribe(store.observer(recorder))

    recorder.start_run("demo", ["only"])

    with SessionLocal() as session:
        assert session.scalars(select(RunEventRecord)).all() == []
    assert store.get("missing") is None


def test_events_are_restored_as_typed_events() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="run-store-2")
    recorder.subscribe(store.observer(recorder))
    store.create_run(recorder.run_id, "demo", ["only"])

    _record_run(recorder, store)

    events = store.events(recorder.run_id)
    assert isinstance(events[0], RunStarted) and events[0].pipeline == "demo"
    assert isinstance(events[1], BlockStarted) and events[1].block == "first"
    assert isinstance(events[2], LogEmitted) and events[2].message == "working"
    assert isinstance(events[-1], RunFinished) and events[-1].status is RunStatus.CANCELLED


def test_list_returns_runs_newest_submission_first_even_when_queued() -> None:
    store = RunStore()
    store.create_run("older", "demo", [])
    store.create_run("newer", "demo", [])
    with SessionLocal() as session:
        run = _record(session, "older")
        assert run is not None
        run.created_at = datetime(2026, 1, 1, tzinfo=UTC)
        run.started_at = datetime(2026, 1, 2, tzinfo=UTC)
        run = _record(session, "newer")
        assert run is not None
        run.created_at = datetime(2026, 2, 1, tzinfo=UTC)
        session.commit()

    runs = store.list()
    assert [record.id for record in runs] == ["newer", "older"]
    assert runs[0].started_at is None
    assert runs[0].created_at == datetime(2026, 2, 1, tzinfo=UTC)


def test_runs_can_be_scoped_to_a_project() -> None:
    store = RunStore()
    with SessionLocal() as session:
        session.add_all(
            [
                Project(id="p" * 32, name="scoped", created_at=datetime.now(UTC)),
                Project(id="q" * 32, name="other-scope", created_at=datetime.now(UTC)),
            ]
        )
        session.commit()

    store.create_run("mine", "demo", [], project_id="p" * 32)
    store.create_run("other", "demo", [], project_id="q" * 32)
    store.create_run("global", "demo", [])

    with SessionLocal() as session:
        run = _record(session, "mine")
        assert run is not None and run.project_id == "p" * 32
        global_run = _record(session, "global")
        assert global_run is not None and global_run.project_id is None

    assert [record.id for record in store.list(project_id="p" * 32)] == ["mine"]
    assert {record.id for record in store.list()} == {"mine", "other", "global"}


def test_recovery_finishes_interrupted_runs_and_leaves_finished_ones() -> None:
    store = RunStore()
    store.create_run("crashed", "demo", ["first", "second"])
    store.create_run("done", "demo", ["first"])
    with SessionLocal() as session:
        crashed = _record(session, "crashed")
        assert crashed is not None
        crashed.status = RunStatus.RUNNING
        crashed.started_at = datetime(2026, 1, 1, tzinfo=UTC)
        blocks = {row.block: row for row in crashed.blocks}
        blocks["first"].status = RunStatus.SUCCEEDED
        blocks["second"].status = RunStatus.RUNNING
        done = _record(session, "done")
        assert done is not None
        done.status = RunStatus.SUCCEEDED
        done.finished_at = datetime(2026, 1, 2, tzinfo=UTC)
        session.commit()

    assert store.recover_interrupted() == ["crashed"]

    recovered = store.get("crashed")
    assert recovered is not None
    assert recovered.status is RunStatus.FAILED
    assert recovered.finished_at is not None
    assert recovered.block("first").status is RunStatus.SUCCEEDED
    assert recovered.block("second").status is RunStatus.FAILED
    assert recovered.block("second").error == "Run interrupted by application restart"
    assert [entry.message for entry in recovered.logs] == ["Run interrupted by application restart"]
    done = store.get("done")
    assert done is not None and done.status is RunStatus.SUCCEEDED
    assert store.recover_interrupted() == []


def test_finalize_cancelled_finishes_a_killed_run() -> None:
    store = RunStore()
    store.create_run("killed", "demo", ["first", "second"])
    with SessionLocal() as session:
        run = _record(session, "killed")
        assert run is not None
        run.status = RunStatus.RUNNING
        blocks = {row.block: row for row in run.blocks}
        blocks["first"].status = RunStatus.RUNNING
        blocks["second"].status = RunStatus.PENDING
        session.commit()

    assert store.finalize_cancelled("killed") is True

    record = store.get("killed")
    assert record is not None
    assert record.status is RunStatus.CANCELLED
    assert record.finished_at is not None
    assert record.block("first").status is RunStatus.CANCELLED
    assert record.block("first").error == "Run cancelled by user"
    assert record.block("second").status is RunStatus.SKIPPED
    assert [event.kind for event in store.events("killed")][-1] == "run_finished"
    assert [entry.message for entry in record.logs] == ["Run cancelled by user"]
    assert store.finalize_cancelled("killed") is False


def test_finalize_failed_reports_a_worker_crash() -> None:
    store = RunStore()
    store.create_run("crashed", "demo", ["first"])
    with SessionLocal() as session:
        run = _record(session, "crashed")
        assert run is not None
        run.status = RunStatus.RUNNING
        run.blocks[0].status = RunStatus.RUNNING
        session.commit()

    assert store.finalize_failed("crashed", "worker exited", log_message="original traceback")

    record = store.get("crashed")
    assert record is not None
    assert record.status is RunStatus.FAILED
    assert record.block("first").status is RunStatus.FAILED
    assert record.block("first").error == "worker exited"
    assert record.logs[-1].message == "original traceback"
    finished = store.events("crashed")[-1]
    assert isinstance(finished, RunFinished)
    assert finished.issue is not None
    assert finished.issue.code == "run_worker_failed"
    assert finished.issue.block is None
    assert store.finalize("unknown", RunStatus.FAILED, "gone") is False


def test_persist_ignores_events_for_a_finalized_run() -> None:
    store = RunStore()
    store.create_run("finalized", "demo", ["first"])
    assert store.finalize_cancelled("finalized") is True

    stale = RunRecord(
        id="finalized",
        status=RunStatus.RUNNING,
        blocks=(BlockRunRecord(block="first", status=RunStatus.RUNNING),),
    )
    store.persist(
        RunFinished(run_id="finalized", at=datetime.now(UTC), status=RunStatus.SUCCEEDED), stale
    )

    record = store.get("finalized")
    assert record is not None and record.status is RunStatus.CANCELLED
    assert [event.kind for event in store.events("finalized")].count("run_finished") == 1


def test_concurrent_finalizers_agree_on_one_outcome() -> None:
    store = RunStore()
    store.create_run("raced", "demo", ["first"])
    with SessionLocal() as session:
        run = _record(session, "raced")
        assert run is not None
        run.status = RunStatus.RUNNING
        session.commit()

    barrier = threading.Barrier(2)
    outcomes: list[bool] = []

    def finish(status: RunStatus, error: str) -> None:
        barrier.wait()
        outcomes.append(store.finalize("raced", status, error))

    threads = [
        threading.Thread(target=finish, args=(RunStatus.CANCELLED, "cancelled")),
        threading.Thread(target=finish, args=(RunStatus.FAILED, "crashed")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert all(not thread.is_alive() for thread in threads)
    assert sorted(outcomes) == [False, True]
    record = store.get("raced")
    assert record is not None and record.status in (RunStatus.CANCELLED, RunStatus.FAILED)
    assert [event.kind for event in store.events("raced")].count("run_finished") == 1


def test_persisted_timestamps_are_utc_aware() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="run-timestamps")
    recorder.subscribe(store.observer(recorder))
    store.create_run(recorder.run_id, "demo", ["first", "second"])

    _record_run(recorder, store)

    record = store.get(recorder.run_id)
    assert record is not None
    stamps = [record.created_at, record.started_at, record.finished_at]
    stamps += [record.block("first").started_at, record.block("first").finished_at]
    assert all(stamp is not None and stamp.tzinfo == UTC for stamp in stamps)


def test_list_summaries_never_parses_event_history() -> None:
    store = RunStore()
    recorder = RunRecorder(run_id="run-summaries")
    store.create_run(recorder.run_id, "demo", ["first"])
    with SessionLocal() as session:
        session.add(
            RunEventRecord(run_id=recorder.run_id, at=datetime.now(UTC), kind="bogus", payload={})
        )
        session.commit()

    summaries = store.list_summaries()

    assert [summary.id for summary in summaries] == ["run-summaries"]
    assert summaries[0].blocks == ()
    assert summaries[0].logs == ()
