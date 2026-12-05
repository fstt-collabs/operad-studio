from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect

from operad_studio.api.db import Base, SessionLocal, engine
from operad_studio.api.models import Pipeline, Project
from operad_studio.api.pipeline_store import (
    DuplicatePipelineNameError,
    PipelineStore,
    UnknownProjectError,
)
from operad_studio.api.project_store import ProjectStore
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines.models import PipelineDefinition


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_pipelines() -> Iterator[None]:
    with SessionLocal() as session:
        session.execute(delete(Pipeline))
        session.execute(delete(Project))
        session.commit()
    yield
    with SessionLocal() as session:
        session.execute(delete(Pipeline))
        session.execute(delete(Project))
        session.commit()


@pytest.fixture
def project_id() -> str:
    return ProjectStore().create("Demo").id


def _definition() -> PipelineDefinition:
    return PipelineDefinition.model_validate(
        {
            "name": "demo",
            "blocks": [{"id": "load", "block": "source", "config": {"path": "in.csv"}}],
        }
    )


def test_migration_creates_the_pipelines_table() -> None:
    assert "pipelines" in inspect(engine).get_table_names()
    assert "pipelines" in Base.metadata.tables


def test_store_round_trips_a_definition(project_id: str) -> None:
    definition = _definition()

    stored = PipelineStore().create(project_id, "  Demo flow  ", definition)

    assert len(stored.id) == 32
    assert stored.name == "Demo flow"
    assert stored.project_id == project_id
    assert stored.created_at == stored.updated_at
    loaded = PipelineStore().get(stored.id)
    assert loaded == stored
    assert loaded is not None and loaded.definition == definition


def test_store_preserves_repeatable_slot_ids_and_link_order(project_id: str) -> None:
    definition = PipelineDefinition.model_validate(
        {
            "name": "demo",
            "blocks": [
                {"id": "first", "block": "source"},
                {"id": "second", "block": "source"},
                {"id": "sink", "block": "collector"},
            ],
            "links": [
                {
                    "source": {"block": source, "port": "data"},
                    "target": {"block": "sink", "port": "datasets", "slot": slot},
                }
                for source, slot in (("second", "slot-b"), ("first", "slot-a"))
            ],
        }
    )
    store = PipelineStore()
    stored = store.create(project_id, "Demo", definition)
    reordered = definition.model_copy(update={"links": tuple(reversed(definition.links))})

    assert store.get(stored.id) == stored
    store.update(stored.id, "Demo", reordered)
    loaded = store.get(stored.id)
    assert loaded is not None and loaded.definition == reordered


def test_store_lists_a_projects_pipelines_oldest_first(project_id: str) -> None:
    store = PipelineStore()
    first = store.create(project_id, "First", _definition())
    second = store.create(project_id, "Second", _definition())

    assert [item.id for item in store.list(project_id)] == [first.id, second.id]


def test_store_rejects_duplicate_names_within_one_project(project_id: str) -> None:
    store = PipelineStore()
    store.create(project_id, "Flow", _definition())

    with pytest.raises(DuplicatePipelineNameError):
        store.create(project_id, "Flow", _definition())

    assert [item.name for item in store.list(project_id)] == ["Flow"]


def test_store_allows_the_same_name_in_different_projects(project_id: str) -> None:
    other = ProjectStore().create("Other").id
    store = PipelineStore()
    store.create(project_id, "Flow", _definition())
    store.create(other, "Flow", _definition())

    assert [item.name for item in store.list(other)] == ["Flow"]


def test_store_rejects_unknown_projects(project_id: str) -> None:
    store = PipelineStore()

    with pytest.raises(UnknownProjectError):
        store.create("missing", "Flow", _definition())
    with pytest.raises(UnknownProjectError):
        store.list("missing")


def test_deleting_a_project_removes_its_pipelines(project_id: str) -> None:
    pipeline = PipelineStore().create(project_id, "Flow", _definition())

    with SessionLocal() as session:
        project = session.get(Project, project_id)
        assert project is not None
        session.delete(project)
        session.commit()

    assert PipelineStore().get(pipeline.id) is None


def test_pipeline_endpoints(client: TestClient, project_id: str) -> None:
    body = {"name": "  Demo flow  ", "definition": _definition().model_dump(mode="json")}

    created = client.post(f"/api/projects/{project_id}/pipelines", json=body)
    assert created.status_code == 201
    stored = created.json()
    assert stored["name"] == "Demo flow"
    assert stored["project_id"] == project_id
    assert len(stored["id"]) == 32

    listed = client.get(f"/api/projects/{project_id}/pipelines")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [stored["id"]]

    fetched = client.get(f"/api/pipelines/{stored['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == stored

    missing = client.get("/api/pipelines/missing")
    assert missing.status_code == 404


def test_update_pipeline_endpoint(client: TestClient, project_id: str) -> None:
    definition = _definition().model_dump(mode="json")
    created = client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": "Original", "definition": definition},
    ).json()
    updated_definition = {**definition, "name": "Updated definition"}

    response = client.put(
        f"/api/pipelines/{created['id']}",
        json={"name": "Renamed", "definition": updated_definition},
    )

    assert response.status_code == 200
    updated = response.json()
    assert updated["id"] == created["id"]
    assert updated["name"] == "Renamed"
    assert updated["definition"]["name"] == "Updated definition"
    assert updated["updated_at"] >= created["updated_at"]


def test_update_pipeline_duplicate_name_returns_409(client: TestClient, project_id: str) -> None:
    definition = _definition().model_dump(mode="json")
    client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": "Taken", "definition": definition},
    )
    other = client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": "Other", "definition": definition},
    ).json()

    response = client.put(
        f"/api/pipelines/{other['id']}",
        json={"name": "Taken", "definition": definition},
    )

    assert response.status_code == 409


def test_delete_pipeline_endpoint(client: TestClient, project_id: str) -> None:
    created = client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": "Disposable", "definition": _definition().model_dump(mode="json")},
    ).json()

    response = client.delete(f"/api/pipelines/{created['id']}")

    assert response.status_code == 204
    assert client.get(f"/api/pipelines/{created['id']}").status_code == 404
    assert client.delete(f"/api/pipelines/{created['id']}").status_code == 404


def test_duplicate_pipeline_name_returns_409(client: TestClient, project_id: str) -> None:
    body = {"name": "Flow", "definition": _definition().model_dump(mode="json")}
    client.post(f"/api/projects/{project_id}/pipelines", json=body)

    response = client.post(f"/api/projects/{project_id}/pipelines", json=body)

    assert response.status_code == 409


def test_unknown_project_returns_404(client: TestClient) -> None:
    body: dict[str, Any] = {"name": "Flow", "definition": _definition().model_dump(mode="json")}

    created = client.post("/api/projects/missing/pipelines", json=body)
    listed = client.get("/api/projects/missing/pipelines")

    assert created.status_code == 404
    assert listed.status_code == 404


def test_invalid_definition_returns_422(client: TestClient, project_id: str) -> None:
    response = client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": "Flow", "definition": {"name": "broken", "blocks": []}},
    )

    assert response.status_code == 422
