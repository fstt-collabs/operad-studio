from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from operad_studio.api.db import SessionLocal
from operad_studio.api.main import app
from operad_studio.api.models import Pipeline, PipelineRun, RunInputRow, RunSnapshotRow
from operad_studio.artifacts.cleanup import clean_artifact_rows
from operad_studio.migrations.runner import migrate
from operad_studio.status import RunStatus


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


def _run(project_id: str, name: str, age: int) -> str:
    run_id = uuid4().hex
    at = datetime.now(UTC) - timedelta(days=age)
    with SessionLocal.begin() as session:
        session.add(
            PipelineRun(
                id=run_id,
                project_id=project_id,
                pipeline=name,
                status=RunStatus.SUCCEEDED,
                created_at=at,
                started_at=at,
                finished_at=at,
            )
        )
    return run_id


def _definition(artifact_id: str) -> dict:
    return {
        "name": "uses artifact",
        "blocks": [
            {"id": "load", "block": "artifact.load", "config": {"artifact_id": artifact_id}}
        ],
        "links": [],
    }


def test_cleanup_keeps_pins_recent_runs_and_reusable_artifacts(client: TestClient) -> None:
    project_id = client.post("/api/projects", json={"name": "Retention demo"}).json()["id"]
    other_id = client.post("/api/projects", json={"name": "Consumers"}).json()["id"]
    oldest = _run(project_id, "Train", 3)
    pinned_run = _run(project_id, "Train", 2)
    latest = _run(project_id, "Train", 1)
    consumer = _run(other_id, "Consume", 1)
    store = app.state.artifact_store
    artifacts = {
        name: store.write(b"bytes", kind="plot", block=name, run=run_id).id
        for name, run_id in (
            ("remove", oldest),
            ("pinned", oldest),
            ("pipeline_input", oldest),
            ("snapshot_input", oldest),
            ("recorded_input", oldest),
            ("pinned_run", pinned_run),
            ("latest", latest),
            ("other_project", consumer),
        )
    }
    with SessionLocal.begin() as session:
        at = datetime.now(UTC)
        session.add(
            Pipeline(
                id=uuid4().hex,
                project_id=other_id,
                name="uses artifact",
                definition=_definition(artifacts["pipeline_input"]),
                created_at=at,
                updated_at=at,
            )
        )
        session.add(
            RunSnapshotRow(
                run_id=consumer,
                definition=_definition(artifacts["snapshot_input"]),
                block_versions={"load": "0.1.0"},
            )
        )
        session.flush()
        session.add(
            RunInputRow(run_id=consumer, kind="artifact", resource_id=artifacts["recorded_input"])
        )

    root = f"/api/projects/{project_id}"
    url = f"{root}/artifacts/cleanup"
    response = client.patch(f"{root}/runs/{pinned_run}/artifact-pin", json={"pinned": True})
    assert response.status_code == 204
    assert client.get(f"/api/runs/{pinned_run}").json()["artifacts_pinned"]
    response = client.patch(
        f"/api/projects/{other_id}/artifacts/{artifacts['pinned']}/pin", json={"pinned": True}
    )
    assert response.status_code == 404
    before_pin = client.get(url, params={"keep": 1}).json()
    assert before_pin["count"] == 2
    response = client.patch(f"{root}/artifacts/{artifacts['pinned']}/pin", json={"pinned": True})
    assert response.status_code == 204
    assert client.post(url, json={"keep": 1, "token": before_pin["token"]}).status_code == 409

    preview = client.get(url, params={"keep": 1}).json()
    assert preview["count"] == 1
    assert preview["bytes"] == len(b"bytes")
    assert client.post(url, json={"keep": 1, "token": preview["token"]}).json() == preview
    assert client.get(f"/api/runs/{oldest}").json()["status"] == "succeeded"
    assert client.get(f"/api/artifacts/{artifacts['remove']}/content").status_code == 410
    assert not (store.root / "objects" / artifacts["remove"]).exists()
    assert not (store.root / "metadata" / f"{artifacts['remove']}.json").exists()
    for name, artifact_id in artifacts.items():
        if name != "remove":
            assert client.get(f"/api/artifacts/{artifact_id}/content").content == b"bytes"

    clean_artifact_rows(store.root, SessionLocal)
    context = client.get(f"{root}/context").json()
    by_id = {artifact["id"]: artifact for artifact in context["artifacts"]}
    assert by_id[artifacts["remove"]]["pruned_at"] is not None
    assert by_id[artifacts["pinned"]]["pinned"]
    assert client.get(url, params={"keep": 1}).json()["count"] == 0


def test_active_runs_prevent_cleanup_after_preview(client: TestClient) -> None:
    project_id = client.post("/api/projects", json={"name": "Active cleanup demo"}).json()["id"]
    old = _run(project_id, "Train", 2)
    latest = _run(project_id, "Train", 1)
    artifact = app.state.artifact_store.write(b"bytes", kind="plot", block="chart", run=old)
    url = f"/api/projects/{project_id}/artifacts/cleanup"
    preview = client.get(url, params={"keep": 1}).json()
    assert preview["count"] == 1
    with SessionLocal.begin() as session:
        run = session.get(PipelineRun, latest)
        assert run is not None
        run.status = RunStatus.RUNNING
    response = client.post(url, json={"keep": 1, "token": preview["token"]})
    assert response.status_code == 409
    assert "active runs" in response.json()["detail"]
    assert client.get(f"/api/artifacts/{artifact.id}/content").content == b"bytes"
    with SessionLocal.begin() as session:
        run = session.get(PipelineRun, latest)
        assert run is not None
        run.status = RunStatus.SUCCEEDED
