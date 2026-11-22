from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect

from operad_studio.api.db import Base, SessionLocal, engine
from operad_studio.api.models import Project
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
