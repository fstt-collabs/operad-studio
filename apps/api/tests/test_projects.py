from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect

from operad_studio.api.db import Base, SessionLocal, engine
from operad_studio.api.main import app
from operad_studio.api.models import PipelineRun, Project
from operad_studio.api.project_store import DuplicateProjectNameError, ProjectStore
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_projects() -> Iterator[None]:
    with SessionLocal() as session:
        session.execute(delete(Project))
        session.commit()
    yield
    with SessionLocal() as session:
        session.execute(delete(Project))
        session.commit()


def test_migration_creates_the_projects_table() -> None:
    assert "projects" in inspect(engine).get_table_names()
    assert "projects" in Base.metadata.tables


def test_store_creates_and_lists_projects() -> None:
    store = ProjectStore()

    first = store.create("  Alpha  ")
    second = store.create("Beta")

    assert len(first.id) == 32
    assert first.name == "Alpha"
    assert first.created_at is not None
    assert [(item.id, item.name) for item in store.list()] == [
        (first.id, "Alpha"),
        (second.id, "Beta"),
    ]

    with SessionLocal() as session:
        stored = session.get(Project, first.id)
        assert stored is not None
        assert stored.name == "Alpha"


def test_store_rejects_duplicate_names_without_adding_a_row() -> None:
    store = ProjectStore()
    store.create("Alpha")

    with pytest.raises(DuplicateProjectNameError):
        store.create("Alpha")

    assert [item.name for item in store.list()] == ["Alpha"]


def test_store_rejects_blank_names() -> None:
    with pytest.raises(ValueError, match="blank"):
        ProjectStore().create("   ")


def test_create_project_endpoint(client: TestClient) -> None:
    response = client.post("/api/projects", json={"name": "  Alpha  "})

    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "Alpha"
    assert len(created["id"]) == 32
    assert created["created_at"]


def test_list_projects_endpoint(client: TestClient) -> None:
    client.post("/api/projects", json={"name": "Alpha"})
    client.post("/api/projects", json={"name": "Beta"})

    response = client.get("/api/projects")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["Alpha", "Beta"]


def test_list_projects_includes_counts_and_last_activity(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Busy"}).json()
    project_id = project["id"]
    definition = {
        "name": "demo",
        "blocks": [{"id": "load", "block": "source", "config": {"path": "in.csv"}}],
        "links": [],
    }
    pipeline = client.post(
        f"/api/projects/{project_id}/pipelines", json={"name": "demo", "definition": definition}
    )
    file = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "in.csv", "content": "YSxiCjEsMgo="},
    )
    assert pipeline.status_code == 201
    assert file.status_code == 201
    app.state.supervisor.store.create_run("a" * 32, "demo", ["load"], project_id=project_id)

    listed = {item["name"]: item for item in client.get("/api/projects").json()}

    assert listed["Busy"]["pipeline_count"] == 1
    assert listed["Busy"]["data_file_count"] == 1
    assert listed["Busy"]["run_count"] == 1
    assert listed["Busy"]["modified_at"] >= listed["Busy"]["created_at"]
    assert listed["Busy"]["last_activity_at"]
    assert all(item["last_activity_at"] for item in listed.values())


def test_empty_project_list_summary_uses_creation_time(client: TestClient) -> None:
    created = client.post("/api/projects", json={"name": "Fresh"}).json()

    listed = client.get("/api/projects").json()[0]

    assert listed["pipeline_count"] == 0
    assert listed["data_file_count"] == 0
    assert listed["run_count"] == 0
    assert listed["modified_at"] == created["created_at"]
    assert listed["last_activity_at"] == created["created_at"]


def test_run_activity_does_not_count_as_a_modification(client: TestClient) -> None:
    created = client.post("/api/projects", json={"name": "Runs only"}).json()
    app.state.supervisor.store.create_run("b" * 32, "demo", [], project_id=created["id"])
    with SessionLocal() as session:
        run = session.get(PipelineRun, "b" * 32)
        assert run is not None
        run.started_at = datetime(2027, 1, 1, tzinfo=UTC)
        session.commit()

    listed = client.get("/api/projects").json()[0]

    assert listed["modified_at"] == created["created_at"]
    assert listed["last_activity_at"] == "2027-01-01T00:00:00Z"


def test_create_and_list_serialize_timestamps_consistently(client: TestClient) -> None:
    created = client.post("/api/projects", json={"name": "Alpha"}).json()

    listed = client.get("/api/projects")

    assert listed.json()[0]["created_at"] == created["created_at"]


def test_duplicate_project_name_returns_409(client: TestClient) -> None:
    client.post("/api/projects", json={"name": "Alpha"})

    response = client.post("/api/projects", json={"name": "Alpha"})

    assert response.status_code == 409


def test_blank_project_name_returns_422(client: TestClient) -> None:
    response = client.post("/api/projects", json={"name": "   "})

    assert response.status_code == 422


def test_rename_project_endpoint(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Alpha"}).json()

    response = client.patch(f"/api/projects/{project['id']}", json={"name": "  Renamed  "})

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed"
    assert response.json()["id"] == project["id"]
    assert [item["name"] for item in client.get("/api/projects").json()] == ["Renamed"]


def test_rename_project_rejects_duplicate_name(client: TestClient) -> None:
    store = ProjectStore()
    first = store.create("Alpha")
    store.create("Beta")

    response = client.patch(f"/api/projects/{first.id}", json={"name": "Beta"})

    assert response.status_code == 409
    assert [item.name for item in store.list()] == ["Alpha", "Beta"]


def test_rename_unknown_project_returns_404(client: TestClient) -> None:
    response = client.patch("/api/projects/" + "0" * 32, json={"name": "New"})

    assert response.status_code == 404


def test_delete_project_removes_its_files(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Disposable"}).json()
    file = client.post(
        f"/api/projects/{project['id']}/data-files",
        json={"name": "data.csv", "content": "YSxiCjEsMgo="},
    ).json()
    file_path = app.state.data_file_store.root / project["id"] / file["id"]
    assert file_path.is_file()

    deleted = client.delete(f"/api/projects/{project['id']}")

    assert deleted.status_code == 204
    assert not file_path.exists()
    assert client.get(f"/api/projects/{project['id']}/context").status_code == 404
    assert client.get(f"/api/data-files/{file['id']}").status_code == 404


def test_delete_project_rejects_active_runs(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Running"}).json()
    app.state.supervisor.store.create_run(
        "a" * 32,
        "long-running",
        ["step"],
        project_id=project["id"],
    )

    response = client.delete(f"/api/projects/{project['id']}")

    assert response.status_code == 409
    assert response.json()["detail"] == "cancel active project runs before deleting the project"
