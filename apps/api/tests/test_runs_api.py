import base64
import hashlib
import json
import os
import time
import uuid
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from operad_studio.api.db import SessionLocal
from operad_studio.api.main import app
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    Pipeline,
    PipelineRun,
    Project,
    RunEventRecord,
    RunSnapshotRow,
)
from operad_studio.api.run_store import RunStore
from operad_studio.blocks import (
    ANY,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Metrics,
    Port,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.issues import ValidationIssue
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import PipelineExecutor, RunStatus
from operad_studio.runs.recorder import RunRecorder
from operad_studio.runs.supervisor import RunSupervisor


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_runs() -> Iterator[None]:
    models = (RunEventRecord, ArtifactMetadataRecord, BlockRun, PipelineRun, Pipeline, Project)
    with SessionLocal() as session:
        for model in models:
            session.execute(delete(model))
        session.commit()
    yield
    with SessionLocal() as session:
        for model in models:
            session.execute(delete(model))
        session.commit()


def _definition() -> dict[str, Any]:
    return {
        "name": "demo",
        "blocks": [
            {"id": "load", "block": "source", "config": {"path": "in.csv"}},
            {"id": "save", "block": "sink", "config": {"path": "out.csv"}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "save", "port": "data"},
            }
        ],
    }


@pytest.fixture
def snapshot_runs(client: TestClient) -> Iterator[TestClient]:
    executor = PipelineExecutor(builtin_runner_registry())
    supervisor = RunSupervisor(
        executor=executor,
        store=RunStore(),
        context=BlockContext(
            run_id="",
            data_files=app.state.data_file_store,
            artifacts=app.state.artifact_store,
        ),
        isolate=False,
    )
    original_supervisor = app.state.supervisor
    original_registry = app.state.block_registry
    app.state.supervisor = supervisor
    try:
        yield client
    finally:
        supervisor.shutdown(wait=True)
        executor.close()
        app.state.supervisor = original_supervisor
        app.state.block_registry = original_registry


def test_run_snapshot_replays_linked_draft_after_source_is_deleted(
    snapshot_runs: TestClient,
) -> None:
    client = snapshot_runs
    pipeline_id = _store_pipeline(client)
    definition = _definition()
    definition["name"] = "Unsaved draft"
    definition["blocks"][0].update(config={"path": "draft.csv"}, position={"x": 25, "y": 50})
    saved = client.post("/api/runs", json={"pipeline_id": pipeline_id})
    assert saved.status_code == 202
    assert (
        client.get(f"/api/runs/{saved.json()['run_id']}/snapshot").json()["definition"]["name"]
        == "demo"
    )

    response = client.post(
        "/api/runs", json={"definition": definition, "draft_pipeline_id": pipeline_id}
    )
    assert response.status_code == 202
    run_id = response.json()["run_id"]
    assert _wait_detail(client, run_id)["status"] == "succeeded"
    stored = client.get(f"/api/runs/{run_id}/snapshot").json()
    assert stored["definition"]["name"] == "Unsaved draft"
    assert stored["definition"]["blocks"][0] == definition["blocks"][0]
    assert stored["block_versions"] == {
        key: app.state.block_registry.get(block).version
        for key, block in (("load", "source"), ("save", "sink"))
    }
    assert stored["inputs"] == []

    assert _wait_detail(client, saved.json()["run_id"])["status"] == "succeeded"
    assert client.delete(f"/api/pipelines/{pipeline_id}").status_code == 204
    replay = client.post(f"/api/runs/{run_id}/rerun")
    assert replay.status_code == 202, replay.text
    replay_id = replay.json()["run_id"]
    assert replay_id != run_id
    detail = _wait_detail(client, replay_id)
    assert detail["status"] == "succeeded"
    assert detail["pipeline_id"] is None
    assert client.get(f"/api/runs/{replay_id}/snapshot").json() == stored


def test_run_snapshot_checks_data_artifacts_and_versions(snapshot_runs: TestClient) -> None:
    client = snapshot_runs
    project_id = client.post("/api/projects", json={"name": uuid.uuid4().hex}).json()["id"]
    source = b"x\n12\n"
    added = client.post(
        f"/api/projects/{project_id}/data-files",
        json={
            "name": "data.csv",
            "content": base64.b64encode(source).decode(),
        },
    )
    assert added.status_code == 201
    file_id = added.json()["id"]
    artifact = app.state.artifact_store.write(
        b"prior output", kind="test", block="prev", run="prior"
    )
    definition = {
        "name": "Standalone draft",
        "blocks": [
            {"id": "load", "block": "data.load_csv", "config": {"file_id": file_id}},
            {"id": "art", "block": "artifact.load", "config": {"artifact_id": artifact.id}},
        ],
    }
    started = client.post("/api/runs", json={"definition": definition, "project_id": project_id})
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    assert _wait_detail(client, run_id)["status"] == "succeeded"
    snap = client.get(f"/api/runs/{run_id}/snapshot").json()
    assert snap["inputs"] == [
        {
            "id": artifact.id,
            "kind": "artifact",
            "checksum": hashlib.sha256(b"prior output").hexdigest(),
        },
        {"id": file_id, "kind": "data_file", "checksum": hashlib.sha256(source).hexdigest()},
    ]
    replay = client.post(f"/api/runs/{run_id}/rerun")
    assert replay.status_code == 202, replay.text
    assert _wait_detail(client, replay.json()["run_id"])["status"] == "succeeded"

    (app.state.data_file_store.root / project_id / file_id).write_bytes(b"x\n99\n")
    app.state.artifact_store.remove_files([artifact.id])
    registry = BlockRegistry()
    registry.register(
        app.state.block_registry.get("data.load_csv").model_copy(update={"version": "2.0.0"})
    )
    app.state.block_registry = registry
    conflict = client.post(f"/api/runs/{run_id}/rerun")
    assert conflict.status_code == 409
    detail = conflict.json()["detail"]
    assert f"Data file {file_id!r} has changed" in detail
    assert f"Artifact {artifact.id!r} is missing" in detail
    assert "(data.load_csv) changed" in detail
    assert "(artifact.load) is missing" in detail


def test_legacy_run_has_no_snapshot(snapshot_runs: TestClient) -> None:
    RunStore().create_run("legacy", "legacy", ())
    assert snapshot_runs.get("/api/runs/legacy/snapshot").status_code == 404


def test_rerun_reports_snapshot_without_a_recorded_block_version(
    snapshot_runs: TestClient,
) -> None:
    client = snapshot_runs
    pipeline_id = _store_pipeline(client)
    started = client.post("/api/runs", json={"pipeline_id": pipeline_id})
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    assert _wait_detail(client, run_id)["status"] == "succeeded"
    with SessionLocal() as session:
        row = session.get(RunSnapshotRow, run_id)
        assert row is not None
        row.block_versions = {}
        session.commit()

    conflict = client.post(f"/api/runs/{run_id}/rerun")
    assert conflict.status_code == 409
    assert "has no recorded version" in conflict.json()["detail"]


def _store_pipeline(client: TestClient, definition: dict[str, Any] | None = None) -> str:
    project = client.post("/api/projects", json={"name": uuid.uuid4().hex}).json()
    response = client.post(
        f"/api/projects/{project['id']}/pipelines",
        json={"name": "stored", "definition": definition or _definition()},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _payload(client: TestClient) -> dict[str, Any]:
    return {"pipeline_id": _store_pipeline(client)}


def _wait_detail(client: TestClient, run_id: str) -> dict[str, Any]:
    # Spawned workers need a cold application import, which can exceed 10s on Windows.
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        detail = response.json()
        if detail["status"] in {"succeeded", "failed", "cancelled"}:
            return detail
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish in time")


def test_start_run_is_non_blocking_and_persists(client: TestClient) -> None:
    payload = _payload(client)
    response = client.post("/api/runs", json=payload)

    assert response.status_code == 202
    started = response.json()
    assert started["status"] == "pending"
    run_id = started["run_id"]

    detail = _wait_detail(client, run_id)
    assert detail["pipeline_id"] == payload["pipeline_id"]
    assert detail["status"] == "succeeded"
    assert [block["status"] for block in detail["blocks"]] == ["succeeded", "succeeded"]
    kinds = [event["kind"] for event in detail["events"]]
    assert kinds[0] == "run_started"
    assert kinds[-1] == "run_finished"


def test_list_and_detail_routes(client: TestClient) -> None:
    run_id = client.post("/api/runs", json=_payload(client)).json()["run_id"]
    _wait_detail(client, run_id)

    listing = client.get("/api/runs")
    assert listing.status_code == 200
    assert [run["id"] for run in listing.json()] == [run_id]

    detail = client.get(f"/api/runs/{run_id}")
    assert detail.status_code == 200
    assert detail.json()["pipeline"] == "demo"
    assert client.get("/api/runs/unknown").status_code == 404


def test_draft_run_keeps_saved_pipeline_link_without_saving(snapshot_runs: TestClient) -> None:
    client = snapshot_runs
    pipeline_id = _store_pipeline(client)
    draft = {**_definition(), "name": "edited draft"}
    payload = {"draft_pipeline_id": pipeline_id, "definition": draft}
    other_project = client.post("/api/projects", json={"name": "other"}).json()
    rejected = client.post("/api/runs", json={**payload, "project_id": other_project["id"]})
    assert rejected.status_code == 404

    started = client.post("/api/runs", json=payload)
    assert started.status_code == 202
    run_id = started.json()["run_id"]
    detail = _wait_detail(client, run_id)
    assert detail["pipeline"] == "edited draft"
    assert detail["pipeline_id"] == pipeline_id
    listing = client.get("/api/runs", params={"pipeline_id": pipeline_id})
    assert [run["id"] for run in listing.json()] == [run_id]
    assert client.get(f"/api/pipelines/{pipeline_id}").json()["definition"]["name"] == "demo"

    assert client.delete(f"/api/pipelines/{pipeline_id}").status_code == 204
    assert client.get(f"/api/runs/{run_id}").json()["pipeline_id"] is None


def test_run_detail_keeps_persisted_evaluation_metrics(client: TestClient) -> None:
    supervisor = app.state.supervisor
    recorder = RunRecorder(run_id=uuid.uuid4().hex)
    recorder.subscribe(supervisor.store.observer(recorder))
    supervisor.store.create_run(recorder.run_id, "demo", ["evaluate"])
    recorder.start_run("demo", ["evaluate"])
    recorder.start_block("evaluate")
    recorder.finish_block(
        "evaluate",
        status=RunStatus.SUCCEEDED,
        outputs={
            "metrics": {
                "kind": "metrics",
                "values": {"accuracy": 0.9, "roc_auc": None, "trained": True, "notes": "n/a"},
            }
        },
    )
    recorder.finish_run(RunStatus.SUCCEEDED)

    response = client.get(f"/api/runs/{recorder.run_id}")

    assert response.status_code == 200
    block = response.json()["blocks"][0]
    assert block["block"] == "evaluate"
    assert block["outputs"]["metrics"] == {
        "kind": "metrics",
        "values": {"accuracy": 0.9, "roc_auc": None, "trained": True, "notes": "n/a"},
    }


def _metrics_api_runner(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any]
) -> Mapping[str, Any]:
    """Produce a real Metrics value through the executor."""
    return {"metrics": Metrics(values={"accuracy": 0.75, "roc_auc": None})}


def test_run_detail_keeps_metrics_from_executed_pipeline(client: TestClient) -> None:
    definition = BlockDefinition(
        id="score",
        name="Score",
        version="1.0.0",
        outputs=(Port(name="metrics", data_type=ANY),),
    )
    registry = builtin_registry()
    registry.register(definition)
    runner_registry = BlockRunnerRegistry()
    runner_registry.register("score", _metrics_api_runner)
    supervisor = RunSupervisor(
        executor=PipelineExecutor(runner_registry),
        store=RunStore(),
        isolate=False,
    )
    original_supervisor = app.state.supervisor
    original_registry = app.state.block_registry
    app.state.supervisor = supervisor
    app.state.block_registry = registry
    try:
        pipeline_id = _store_pipeline(
            client,
            {
                "name": "metrics-run",
                "blocks": [{"id": "score", "block": "score", "config": {}}],
                "links": [],
            },
        )
        run_id = client.post("/api/runs", json={"pipeline_id": pipeline_id}).json()["run_id"]
        detail = _wait_detail(client, run_id)
    finally:
        supervisor.shutdown(wait=True)
        app.state.supervisor = original_supervisor
        app.state.block_registry = original_registry

    assert detail["status"] == "succeeded"
    assert detail["blocks"][0]["outputs"]["metrics"] == {
        "kind": "metrics",
        "values": {"accuracy": 0.75, "roc_auc": None},
    }


def test_started_run_is_linked_to_the_pipeline_project(client: TestClient) -> None:
    pipeline_id = _store_pipeline(client)
    with SessionLocal() as session:
        pipeline = session.get(Pipeline, pipeline_id)
        assert pipeline is not None
        project_id = pipeline.project_id

    run_id = client.post("/api/runs", json={"pipeline_id": pipeline_id}).json()["run_id"]

    with SessionLocal() as session:
        run = session.get(PipelineRun, run_id)
        assert run is not None and run.project_id == project_id


def test_invalid_stored_pipeline_is_rejected(client: TestClient) -> None:
    definition = _definition()
    definition["blocks"].append(dict(definition["blocks"][0]))

    response = client.post("/api/runs", json={"pipeline_id": _store_pipeline(client, definition)})

    assert response.status_code == 422
    (issue,) = response.json()["detail"]["issues"]
    assert issue["code"] == "duplicate_instance"
    assert issue["block"] == "load"


def test_invalid_block_config_can_be_saved_but_cannot_run(client: TestClient) -> None:
    definition = {
        "name": "invalid settings",
        "blocks": [{"id": "load", "block": "source", "config": {"path": ""}}],
        "links": [],
    }
    pipeline_id = _store_pipeline(client, definition)
    stored = client.get(f"/api/pipelines/{pipeline_id}")
    assert stored.json()["definition"]["blocks"][0]["config"] == {"path": ""}

    validation = client.post("/api/pipelines/validate", json=definition)
    assert validation.status_code == 200
    assert not validation.json()["valid"]
    issue = validation.json()["issues"][0]
    assert issue["code"] == "invalid_block_config"
    assert issue["block"] == "load"
    assert issue["field_path"] == ["path"]

    for payload in ({"pipeline_id": pipeline_id}, {"definition": definition}):
        response = client.post("/api/runs", json=payload)
        assert response.status_code == 422
        assert response.json()["detail"]["issues"] == [
            {key: value for key, value in issue.items() if value is not None}
        ]


def test_unknown_pipeline_is_rejected(client: TestClient) -> None:
    response = client.post("/api/runs", json={"pipeline_id": "missing"})

    assert response.status_code == 404
    assert "missing" in response.json()["detail"]


def test_inline_definition_runs_without_being_stored(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": uuid.uuid4().hex}).json()

    response = client.post(
        "/api/runs",
        json={"project_id": project["id"], "definition": _definition()},
    )

    assert response.status_code == 202
    run_id = response.json()["run_id"]
    detail = _wait_detail(client, run_id)
    assert detail["status"] == "succeeded"
    assert detail["pipeline"] == "demo"
    # The draft run is linked to the project but stores no pipeline definition.
    assert client.get(f"/api/projects/{project['id']}/pipelines").json() == []
    with SessionLocal() as session:
        run = session.get(PipelineRun, run_id)
        assert run is not None and run.project_id == project["id"]


def test_start_run_requires_exactly_one_source(client: TestClient) -> None:
    both = client.post("/api/runs", json={"pipeline_id": "x", "definition": _definition()})
    neither = client.post("/api/runs", json={})

    assert both.status_code == 422
    assert neither.status_code == 422


def test_invalid_inline_definition_is_rejected(client: TestClient) -> None:
    definition = _definition()
    definition["blocks"].append(dict(definition["blocks"][0]))

    response = client.post("/api/runs", json={"definition": definition})

    assert response.status_code == 422
    (issue,) = response.json()["detail"]["issues"]
    assert issue["code"] == "duplicate_instance"
    assert issue["block"] == "load"


def test_stream_sends_events_then_a_final_snapshot(client: TestClient) -> None:
    run_id = client.post("/api/runs", json=_payload(client)).json()["run_id"]

    kinds: list[str] = []
    event_kinds: list[str] = []
    final: dict[str, Any] = {}
    with client.stream("GET", f"/api/runs/{run_id}/stream") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        name = ""
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                payload = json.loads(line.removeprefix("data: "))
                kinds.append(name)
                if name == "event":
                    event_kinds.append(payload["kind"])
                elif name == "snapshot":
                    final = payload
        assert response.headers["cache-control"] == "no-cache"

    assert kinds[0] == "run"
    assert event_kinds[0] == "run_started"
    assert event_kinds[-1] == "run_finished"
    assert final["status"] == "succeeded"
    assert [block["status"] for block in final["blocks"]] == ["succeeded", "succeeded"]


def test_stream_replays_only_events_after_the_cursor(client: TestClient) -> None:
    run_id = client.post("/api/runs", json=_payload(client)).json()["run_id"]
    _wait_detail(client, run_id)

    with client.stream("GET", f"/api/runs/{run_id}/stream", params={"after": 10_000}) as response:
        replayed = [line for line in response.iter_lines() if line.startswith("event: event")]

    assert replayed == []


@pytest.mark.parametrize("failure", ["block", "worker", "legacy"])
def test_resumed_snapshot_matches_run_detail_for_failures(client: TestClient, failure: str) -> None:
    store = app.state.supervisor.store
    recorder = RunRecorder()
    run_id = recorder.run_id
    store.create_run(run_id, "failed run", ["load"])
    recorder.subscribe(store.observer(recorder))
    message = "could not read data"
    if failure == "worker":
        assert store.finalize_failed(run_id, message, log_message="worker traceback")
    else:
        recorder.start_run("failed run", ["load"])
        recorder.start_block("load")
        recorder.log("block traceback", block="load")
        issue = (
            ValidationIssue(
                code="block_execution_failed",
                message=message,
                block="load",
                port="data",
                side="output",
            )
            if failure == "block"
            else None
        )
        recorder.finish_block("load", status=RunStatus.FAILED, error=message, issue=issue)
        recorder.finish_run(RunStatus.FAILED)
        if failure == "legacy":
            with SessionLocal() as session:
                for event in session.scalars(select(RunEventRecord).filter_by(run_id=run_id)):
                    event.payload = {
                        key: value for key, value in event.payload.items() if key != "issue"
                    }
                session.commit()

    detail = client.get(f"/api/runs/{run_id}")
    assert detail.status_code == 200
    body = detail.json()
    events = body.pop("events")
    (block,) = body["blocks"]
    if failure == "worker":
        assert body["issue"]["code"] == "run_worker_failed"
        assert body["issue"]["block"] is None
        assert body["issue"] == events[-1]["issue"]
        assert body["logs"][-1]["message"] == "worker traceback"
        assert block["issue"] is None
    else:
        assert body["issue"] is None
        assert block["error"] == message
        assert block["logs"][-1]["message"] == "block traceback"
        stored_failure = next(event for event in events if event["kind"] == "block_failed")
        assert block["issue"] == stored_failure["issue"]
        if failure == "block":
            assert block["issue"]["code"] == "block_execution_failed"
            assert block["issue"]["block"] == "load"
            assert block["issue"]["port"] == "data"
        else:
            assert block["issue"] is None

    with client.stream(
        "GET", f"/api/runs/{run_id}/stream", params={"after": store.last_event_id(run_id)}
    ) as response:
        assert response.status_code == 200
        messages = [chunk.splitlines() for chunk in response.read().decode().strip().split("\n\n")]

    assert [lines[0] for lines in messages] == ["event: run", "event: snapshot"]
    assert json.loads(messages[1][1].removeprefix("data: ")) == {**body, "events": []}


def test_stream_route_rejects_an_unknown_run(client: TestClient) -> None:
    assert client.get("/api/runs/unknown/stream").status_code == 404


def _stuck_api_runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Module-level runner so a spawned pipeline process can import it."""
    Path(config["marker"]).write_text("started")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.05)
    return {"value": 1}


class _ApiRunnerFactory:
    """Picklable registry factory for the cancellation route test."""

    def __call__(self) -> BlockRunnerRegistry:
        registry = BlockRunnerRegistry()
        registry.register("hold", _stuck_api_runner)
        return registry


def _timed_probe_runner(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any]
) -> Mapping[str, Any]:
    """Record a start/finish interval in a spawned worker, then return."""
    marker = Path(config["marker"])
    started = time.monotonic()
    marker.write_text(json.dumps({"started": started, "pid": os.getpid()}))
    time.sleep(float(config["seconds"]))
    marker.write_text(
        json.dumps({"started": started, "finished": time.monotonic(), "pid": os.getpid()})
    )
    return {"value": 1}


class _TimedProbeRunnerFactory:
    """Picklable registry factory for the resource-limit project test."""

    def __call__(self) -> BlockRunnerRegistry:
        registry = BlockRunnerRegistry()
        registry.register("probe.hold", _timed_probe_runner)
        return registry


def test_cancel_route_stops_an_active_run(client: TestClient, tmp_path: Path) -> None:
    definition = BlockDefinition(
        id="hold",
        name="Hold",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    pipeline_id = _store_pipeline(
        client,
        {
            "name": "blocking",
            "blocks": [
                {"id": "only", "block": "hold", "config": {"marker": str(tmp_path / "started")}}
            ],
            "links": [],
        },
    )
    supervisor = RunSupervisor(
        executor=PipelineExecutor(BlockRunnerRegistry()),
        store=RunStore(),
        max_workers=1,
        registry_factory=_ApiRunnerFactory(),
    )
    original = app.state.supervisor
    registry = app.state.block_registry
    registry.register(definition)
    app.state.supervisor = supervisor
    try:
        run_id = client.post("/api/runs", json={"pipeline_id": pipeline_id}).json()["run_id"]
        # Starting the isolated worker can take more than 10 seconds on Windows.
        detail: Any = {}
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            detail = client.get(f"/api/runs/{run_id}").json()
            if detail["blocks"] and detail["blocks"][0]["status"] == "running":
                break
            time.sleep(0.01)
        else:
            raise AssertionError(f"block did not start: {detail}")

        response = client.post(f"/api/runs/{run_id}/cancel")
        assert response.status_code == 202

        detail = _wait_detail(client, run_id)
        assert detail["status"] == "cancelled"
        assert detail["blocks"][0]["status"] == "cancelled"
        assert detail["blocks"][0]["error"] == "Run cancelled by user"
    finally:
        supervisor.shutdown(wait=True)
        app.state.supervisor = original


def test_hidden_showcase_timer_runs_queues_and_cancels(client: TestClient) -> None:
    from scripts.showcase.test_blocks import manual_timer

    assert "Test" not in {block["category"] for block in client.get("/api/blocks").json()}
    pipeline_id = _store_pipeline(client, manual_timer().definition.model_dump(mode="json"))
    executor = PipelineExecutor(builtin_runner_registry())
    supervisor = RunSupervisor(executor=executor, store=RunStore(), max_workers=1)
    original = app.state.supervisor
    app.state.supervisor = supervisor
    try:
        first = client.post("/api/runs", json={"pipeline_id": pipeline_id})
        assert first.status_code == 202
        running = first.json()["run_id"]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            record = supervisor.get(running)
            assert record is not None
            if record.block("timer").status == RunStatus.RUNNING:
                break
            time.sleep(0.05)
        else:
            pytest.fail("The showcase timer never started")

        second = client.post("/api/runs", json={"pipeline_id": pipeline_id})
        assert second.status_code == 202
        queued = second.json()["run_id"]
        assert client.get(f"/api/runs/{queued}").json()["status"] == "pending"
        assert client.post(f"/api/runs/{queued}/cancel").status_code == 202
        assert _wait_detail(client, queued)["status"] == "cancelled"
        assert client.post(f"/api/runs/{running}/cancel").status_code == 202
        assert _wait_detail(client, running)["status"] == "cancelled"
    finally:
        supervisor.shutdown(wait=True)
        executor.close()
        app.state.supervisor = original


def test_project_resource_limits_queue_long_custom_pipelines(
    client: TestClient, tmp_path: Path
) -> None:
    definition = BlockDefinition(
        id="probe.hold",
        name="Probe Hold",
        version="1.0.0",
        outputs=(Port(name="value", data_type=ANY),),
    )
    registry = app.state.block_registry
    registry.register(definition)
    supervisor = RunSupervisor(
        executor=PipelineExecutor(BlockRunnerRegistry()),
        store=RunStore(),
        max_workers=1,
        registry_factory=_TimedProbeRunnerFactory(),
    )
    original_supervisor = app.state.supervisor
    app.state.supervisor = supervisor

    def detail(run_id: str) -> dict[str, Any]:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        return response.json()

    def block(run_id: str, block_id: str) -> dict[str, Any]:
        return next(item for item in detail(run_id)["blocks"] if item["block"] == block_id)

    def wait_for_running_block(run_id: str, block_id: str) -> None:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if block(run_id, block_id)["status"] == "running":
                return
            time.sleep(0.01)
        raise AssertionError(f"block {block_id!r} of run {run_id} did not start")

    try:
        project_response = client.post(
            "/api/projects", json={"name": f"Resource limits {uuid.uuid4().hex}"}
        )
        assert project_response.status_code == 201
        project_id = project_response.json()["id"]

        def store_pipeline(name: str, blocks: list[dict[str, Any]]) -> str:
            response = client.post(
                f"/api/projects/{project_id}/pipelines",
                json={
                    "name": name,
                    "definition": {"name": name, "blocks": blocks, "links": []},
                },
            )
            assert response.status_code == 201
            return response.json()["id"]

        def probe_block(block_id: str, marker: Path, seconds: float) -> dict[str, Any]:
            return {
                "id": block_id,
                "block": "probe.hold",
                "config": {"marker": str(marker), "seconds": seconds},
            }

        first_marker = tmp_path / "first.json"
        second_marker = tmp_path / "second.json"
        queued_marker = tmp_path / "queued.json"
        next_marker = tmp_path / "next.json"
        first_pipeline = store_pipeline(
            "Sequential long pipeline",
            [
                probe_block("first", first_marker, 2.0),
                probe_block("second", second_marker, 2.0),
            ],
        )
        queued_pipeline = store_pipeline(
            "Queued long pipeline", [probe_block("only", queued_marker, 2.0)]
        )
        next_pipeline = store_pipeline(
            "Next long pipeline", [probe_block("only", next_marker, 1.0)]
        )

        def start(pipeline_id: str) -> str:
            response = client.post("/api/runs", json={"pipeline_id": pipeline_id})
            assert response.status_code == 202
            return response.json()["run_id"]

        first_run = start(first_pipeline)
        wait_for_running_block(first_run, "first")
        queued_run = start(queued_pipeline)
        next_run = start(next_pipeline)

        assert detail(first_run)["status"] == "running"
        assert block(first_run, "second")["status"] == "pending"
        queued_detail = detail(queued_run)
        assert queued_detail["status"] == "pending"
        assert queued_detail["started_at"] is None
        assert queued_detail["blocks"][0]["status"] == "pending"
        assert detail(next_run)["status"] == "pending"

        assert client.post(f"/api/runs/{queued_run}/cancel").status_code == 202
        cancelled = _wait_detail(client, queued_run)
        assert cancelled["status"] == "cancelled"
        assert cancelled["started_at"] is None
        assert cancelled["blocks"][0]["status"] == "skipped"
        assert not queued_marker.exists()

        assert _wait_detail(client, first_run)["status"] == "succeeded"
        first_interval = json.loads(first_marker.read_text())
        second_interval = json.loads(second_marker.read_text())
        assert first_interval["finished"] <= second_interval["started"]

        assert _wait_detail(client, next_run)["status"] == "succeeded"
        next_interval = json.loads(next_marker.read_text())
        assert second_interval["finished"] <= next_interval["started"]
        assert not queued_marker.exists()
    finally:
        supervisor.shutdown(wait=True)
        app.state.supervisor = original_supervisor
        registry._blocks.pop(definition.id, None)


def test_cancel_route_rejects_unknown_and_finished_runs(client: TestClient) -> None:
    assert client.post("/api/runs/unknown/cancel").status_code == 404

    run_id = client.post("/api/runs", json=_payload(client)).json()["run_id"]
    _wait_detail(client, run_id)
    assert client.post(f"/api/runs/{run_id}/cancel").status_code == 409


def test_inline_run_with_unknown_project_is_rejected(client: TestClient) -> None:
    response = client.post("/api/runs", json={"project_id": "missing", "definition": _definition()})

    assert response.status_code == 404
    assert "missing" in response.json()["detail"]


def test_corrupt_stored_definition_is_reported_not_raised(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": uuid.uuid4().hex}).json()
    created = client.post(
        f"/api/projects/{project['id']}/pipelines",
        json={"name": "demo", "definition": _definition()},
    )
    pipeline_id = created.json()["id"]
    with SessionLocal() as session:
        row = session.get(Pipeline, pipeline_id)
        assert row is not None
        row.definition = {"name": 123}
        session.commit()

    assert client.get(f"/api/pipelines/{pipeline_id}").status_code == 500
    assert client.post("/api/runs", json={"pipeline_id": pipeline_id}).status_code == 409
