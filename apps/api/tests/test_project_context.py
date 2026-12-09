import base64
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    DataFile,
    Pipeline,
    PipelineRun,
    Project,
    RunEventRecord,
)
from operad_studio.api.run_store import RunStore
from operad_studio.artifacts import ArtifactStore
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


def _clear() -> None:
    models = (
        RunEventRecord,
        ArtifactMetadataRecord,
        BlockRun,
        PipelineRun,
        DataFile,
        Pipeline,
        Project,
    )
    with SessionLocal() as session:
        for model in models:
            session.execute(delete(model))
        session.commit()


@pytest.fixture(autouse=True)
def _clean_context() -> Iterator[None]:
    _clear()
    yield
    _clear()


def _project(client: TestClient, name: str) -> dict[str, object]:
    response = client.post("/api/projects", json={"name": name})
    assert response.status_code == 201
    return response.json()


def _pipeline(client: TestClient, project_id: str, name: str) -> str:
    definition = {
        "name": name,
        "blocks": [{"id": "load", "block": "source", "config": {"path": "in.csv"}}],
        "links": [],
    }
    response = client.post(
        f"/api/projects/{project_id}/pipelines", json={"name": name, "definition": definition}
    )
    assert response.status_code == 201
    return response.json()["id"]


def _start_run(client: TestClient, pipeline_id: str) -> str:
    response = client.post("/api/runs", json={"pipeline_id": pipeline_id})
    assert response.status_code == 202
    return response.json()["run_id"]


def test_context_gathers_one_projects_pipelines_files_runs_and_artifacts(
    client: TestClient, tmp_path
) -> None:
    project = _project(client, "Demo")
    project_id = str(project["id"])
    other_id = str(_project(client, "Other")["id"])
    pipeline_id = _pipeline(client, project_id, "demo")
    content = base64.b64encode(b"a,b\n1,2\n").decode()
    saved = client.post(
        f"/api/projects/{project_id}/data-files", json={"name": "input.csv", "content": content}
    )
    assert saved.status_code == 201
    run_id = _start_run(client, pipeline_id)
    store = ArtifactStore(root=tmp_path, session_factory=SessionLocal)
    artifact = store.write(b"model", kind="model", block="train", run=run_id)

    other_run = _start_run(client, _pipeline(client, other_id, "other"))
    store.write(b"other", kind="model", block="train", run=other_run)

    response = client.get(f"/api/projects/{project_id}/context")

    assert response.status_code == 200
    context = response.json()
    assert context["project"] == project
    assert [item["id"] for item in context["pipelines"]] == [pipeline_id]
    assert [item["id"] for item in context["data_files"]] == [saved.json()["id"]]
    assert [item["id"] for item in context["runs"]] == [run_id]
    assert [item["id"] for item in context["artifacts"]] == [artifact.id]
    assert context["artifacts"][0] == {
        "id": artifact.id,
        "kind": "model",
        "size": 5,
        "checksum": store.get_metadata(artifact).checksum,
        "block": "train",
        "run_id": run_id,
        "filename": None,
        "pinned": False,
        "pruned_at": None,
    }


def test_context_is_empty_for_a_new_project_and_404_for_an_unknown_one(
    client: TestClient,
) -> None:
    project_id = str(_project(client, "Empty")["id"])

    response = client.get(f"/api/projects/{project_id}/context")

    assert response.status_code == 200
    context = response.json()
    assert context["project"]["id"] == project_id
    assert context["project"]["name"] == "Empty"
    assert context["pipelines"] == []
    assert context["data_files"] == []
    assert context["runs"] == []
    assert context["artifacts"] == []
    assert client.get("/api/projects/missing/context").status_code == 404


def test_context_lists_runs_newest_first(client: TestClient) -> None:
    project_id = str(_project(client, "Ordered")["id"])
    store = RunStore()
    store.create_run("older", "demo", [], project_id=project_id)
    store.create_run("newer", "demo", [], project_id=project_id)
    with SessionLocal() as session:
        older = session.get(PipelineRun, "older")
        newer = session.get(PipelineRun, "newer")
        assert older is not None and newer is not None
        older.started_at = datetime(2026, 1, 1, tzinfo=UTC)
        newer.started_at = datetime(2026, 2, 1, tzinfo=UTC)
        session.commit()

    context = client.get(f"/api/projects/{project_id}/context").json()

    assert [run["id"] for run in context["runs"]] == ["newer", "older"]
    assert context["runs"][0]["status"] == "pending"
    assert context["runs"][0]["started_at"] == "2026-02-01T00:00:00Z"
