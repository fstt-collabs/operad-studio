import base64
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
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


def test_column_endpoint_uses_csv_header_without_preview_truncation(
    client: TestClient, project_id: str
) -> None:
    names = ["long_" + "x" * 160, "quoted, column", *[f"column_{i}" for i in range(15)]]
    header = ",".join(f'"{column}"' for column in names)
    file = DataFileStore().save(project_id, "wide.csv", f"{header}\n".encode())
    response = client.get(f"/api/data-files/{file.id}/columns")
    assert response.status_code == 200
    assert response.json() == names
    assert client.get("/api/data-files/missing/columns").status_code == 404


def test_column_endpoint_uses_json_lines_and_selected_excel_sheet(
    client: TestClient, project_id: str
) -> None:
    file = DataFileStore().save(project_id, "example.ndjson", b'{"a": 1}\n{"b": 2}\n')
    response = client.get(
        f"/api/data-files/{file.id}/columns", params={"loader": "json", "lines": 1}
    )
    assert response.json() == ["a", "b"]

    workbook = Workbook()
    workbook.create_sheet("Schema").append(["energy", "temperature"])
    with BytesIO() as data:
        workbook.save(data)
        file = DataFileStore().save(project_id, "example.xlsx", data.getvalue())
    response = client.get(
        f"/api/data-files/{file.id}/columns", params={"loader": "excel", "sheet_name": "Schema"}
    )
    assert response.json() == ["energy", "temperature"]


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


def test_data_file_preview_is_bounded(client: TestClient, project_id: str) -> None:
    content = b"a,b\n" + b"1,2\n" * (64 * 1024)
    created = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "large.csv", "content": base64.b64encode(content).decode()},
    )
    assert created.status_code == 201
    url = f"/api/data-files/{created.json()['id']}/content"

    preview = client.get(url, params={"preview": "true"})

    assert preview.status_code == 200
    assert preview.content == content[: 64 * 1024 + 1]
    assert client.get(url).content == content


def test_table_preview_includes_the_end_of_large_files(client: TestClient, project_id: str) -> None:
    header = ",".join(f"column{index}" for index in range(12))
    middle = ",".join(["value"] * 12)
    last = ",".join([str(index) for index in range(11)] + ['"last\ncell"'])
    content = "\n".join([header, *([middle] * 2000), last]).encode()
    created = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": "large.csv", "content": base64.b64encode(content).decode()},
    )
    assert created.status_code == 201

    response = client.get(
        f"/api/data-files/{created.json()['id']}/content", params={"table": "csv"}
    )

    assert response.status_code == 200
    table = response.json()
    assert table["columnCount"] == 12
    assert [column["index"] for column in table["columns"]] == [0, 1, 2, 3, 4, 5, 9, 10, 11]
    assert table["rowCount"] == 2001
    assert [row["number"] for row in table["rows"]] == [*range(1, 13), *range(1997, 2002)]
    assert table["rows"][-1]["values"] == ["0", "1", "2", "3", "4", "5", "9", "10", "last\ncell"]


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


def test_save_removes_partial_file_when_the_write_fails(
    project_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def partial_write(path: Path, data: bytes) -> int:
        with path.open("wb") as handle:
            handle.write(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", partial_write)
    store = DataFileStore()

    with pytest.raises(OSError, match="disk full"):
        store.save(project_id, "input.csv", b"full contents")

    project_dir = store.root / project_id
    assert not project_dir.exists() or not list(project_dir.iterdir())
