import base64
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, inspect

from operad_studio.api.data_file_store import (
    DataFileIntegrityError,
    DataFileNotFoundError,
    DataFileStore,
    DuplicateDataFileNameError,
)
from operad_studio.api.db import Base, SessionLocal, engine
from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.main import app
from operad_studio.api.models import DataFile, PipelineRun, Project
from operad_studio.api.project_store import ProjectStore
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_data_files() -> Iterator[None]:
    with SessionLocal() as session:
        session.execute(delete(DataFile))
        session.execute(delete(PipelineRun))
        session.execute(delete(Project))
        session.commit()
    yield
    with SessionLocal() as session:
        session.execute(delete(DataFile))
        session.execute(delete(PipelineRun))
        session.execute(delete(Project))
        session.commit()


@pytest.fixture
def project_id() -> str:
    return ProjectStore().create("Demo").id


def test_migration_creates_the_data_files_table() -> None:
    assert "data_files" in inspect(engine).get_table_names()
    assert "data_files" in Base.metadata.tables


def test_store_saves_and_reads_a_file(project_id: str, tmp_path) -> None:
    store = DataFileStore(root=tmp_path)

    saved = store.save(project_id, "  input.csv  ", b"a,b\n1,2\n")

    assert saved.name == "input.csv"
    assert saved.size == 8
    assert len(saved.checksum) == 64
    assert store.get(saved.id) == saved
    assert [item.id for item in store.list(project_id)] == [saved.id]
    assert store.read(saved.id) == b"a,b\n1,2\n"
    assert (tmp_path / project_id / saved.id).read_bytes() == b"a,b\n1,2\n"


def test_duplicate_name_does_not_leave_a_file(project_id: str, tmp_path) -> None:
    store = DataFileStore(root=tmp_path)
    store.save(project_id, "input.csv", b"one")

    with pytest.raises(DuplicateDataFileNameError):
        store.save(project_id, "input.csv", b"two")

    assert [item.name for item in store.list(project_id)] == ["input.csv"]
    assert len(list((tmp_path / project_id).iterdir())) == 1


def test_unknown_project_does_not_leave_a_file(tmp_path) -> None:
    store = DataFileStore(root=tmp_path)

    with pytest.raises(UnknownProjectError):
        store.save("missing", "input.csv", b"one")

    assert not (tmp_path / "missing").exists()


def test_read_rejects_unknown_and_missing_files(project_id: str, tmp_path) -> None:
    store = DataFileStore(root=tmp_path)
    saved = store.save(project_id, "input.csv", b"data")

    with pytest.raises(DataFileNotFoundError):
        store.read("missing")
    (tmp_path / project_id / saved.id).unlink()
    with pytest.raises(DataFileNotFoundError):
        store.read(saved.id)


def test_read_detects_a_tampered_file(project_id: str, tmp_path) -> None:
    store = DataFileStore(root=tmp_path)
    saved = store.save(project_id, "input.csv", b"data")

    (tmp_path / project_id / saved.id).write_bytes(b"evil")

    with pytest.raises(DataFileIntegrityError):
        store.read(saved.id)


def test_deleting_a_project_removes_its_data_file_rows(project_id: str, tmp_path) -> None:
    saved = DataFileStore(root=tmp_path).save(project_id, "input.csv", b"data")

    with SessionLocal() as session:
        project = session.get(Project, project_id)
        assert project is not None
        session.delete(project)
        session.commit()

    with SessionLocal() as session:
        assert session.get(DataFile, saved.id) is None


def test_data_file_endpoints(client: TestClient, project_id: str) -> None:
    content = base64.b64encode(b"a,b\n1,2\n").decode()
    created = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "  input.csv  ", "content": content},
    )

    assert created.status_code == 201
    saved = created.json()
    assert saved["name"] == "input.csv"
    assert saved["size"] == 8
    assert saved["project_id"] == project_id

    listed = client.get(f"/api/projects/{project_id}/data-files")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [saved["id"]]

    fetched = client.get(f"/api/data-files/{saved['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == saved

    downloaded = client.get(f"/api/data-files/{saved['id']}/content")
    assert downloaded.status_code == 200
    assert downloaded.content == b"a,b\n1,2\n"


def test_duplicate_data_file_name_returns_409(client: TestClient, project_id: str) -> None:
    body = {"name": "input.csv", "content": base64.b64encode(b"data").decode()}
    client.post(f"/api/projects/{project_id}/data-files", json=body)

    response = client.post(f"/api/projects/{project_id}/data-files", json=body)

    assert response.status_code == 409


def test_unknown_project_returns_404(client: TestClient) -> None:
    body = {"name": "input.csv", "content": base64.b64encode(b"data").decode()}

    created = client.post("/api/projects/missing/data-files", json=body)
    listed = client.get("/api/projects/missing/data-files")

    assert created.status_code == 404
    assert listed.status_code == 404


def test_unknown_data_file_returns_404(client: TestClient) -> None:
    assert client.get("/api/data-files/missing").status_code == 404
    assert client.get("/api/data-files/missing/content").status_code == 404


def test_delete_data_file_endpoint_removes_metadata_and_bytes(
    client: TestClient, project_id: str
) -> None:
    content = base64.b64encode(b"a,b\n1,2\n").decode()
    file = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "input.csv", "content": content},
    ).json()
    path = app.state.data_file_store.root / project_id / file["id"]
    assert path.is_file()

    deleted = client.delete(f"/api/data-files/{file['id']}")

    assert deleted.status_code == 204
    assert not path.exists()
    assert client.get(f"/api/data-files/{file['id']}").status_code == 404
    assert client.get(f"/api/data-files/{file['id']}/content").status_code == 404
    assert client.delete(f"/api/data-files/{file['id']}").status_code == 404


def test_delete_data_file_is_rejected_while_a_run_is_active(
    client: TestClient, project_id: str
) -> None:
    file = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "input.csv", "content": base64.b64encode(b"a,b\n1,2\n").decode()},
    ).json()
    app.state.supervisor.store.create_run("b" * 32, "running", ["step"], project_id=project_id)

    response = client.delete(f"/api/data-files/{file['id']}")

    assert response.status_code == 409
    assert client.get(f"/api/data-files/{file['id']}").status_code == 200


def test_invalid_base64_returns_422(client: TestClient, project_id: str) -> None:
    response = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "input.csv", "content": "not base64!"},
    )

    assert response.status_code == 422
