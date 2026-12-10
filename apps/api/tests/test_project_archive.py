import base64
import json
from collections.abc import Callable, Iterator
from io import BytesIO
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.models import Pipeline
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture
def source(client: TestClient) -> Iterator[tuple[dict, dict, dict, bytes]]:
    project = client.post("/api/projects", json={"name": "Archive source"}).json()
    try:
        contents = b"name,value\nalpha,42\n"
        file = client.post(
            f"/api/projects/{project['id']}/data-files",
            json={"name": "input.csv", "content": base64.b64encode(contents).decode()},
        ).json()
        pipeline = client.post(
            f"/api/projects/{project['id']}/pipelines",
            json={
                "name": "Load data",
                "definition": {
                    "name": "Load data",
                    "blocks": [
                        {
                            "id": "load",
                            "block": "data.load_csv",
                            "config": {"file_id": file["id"]},
                            "position": {"x": 32, "y": 40},
                        }
                    ],
                    "links": [],
                },
            },
        ).json()
        yield project, file, pipeline, contents
    finally:
        for name in ("Archive source", "Archive source (2)"):
            for entry in client.get("/api/projects").json():
                if entry["name"] == name:
                    client.delete(f"/api/projects/{entry['id']}")


def _modified_zip(
    data: bytes, transform: Callable[[dict[str, Any], dict[str, bytes]], None]
) -> bytes:
    with ZipFile(BytesIO(data)) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(entries.pop("manifest.json"))
    transform(manifest, entries)
    result = BytesIO()
    with ZipFile(result, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, contents in entries.items():
            archive.writestr(name, contents)
    return result.getvalue()


def test_project_archive_round_trip(client: TestClient, source) -> None:
    project, file, pipeline, contents = source
    exported = client.get(f"/api/projects/{project['id']}/export")
    assert exported.status_code == 200
    assert exported.headers["content-type"] == "application/zip"
    imported = client.post("/api/projects/import", content=exported.content)
    assert imported.status_code == 201, imported.text
    assert imported.json()["warnings"] == []
    restored = imported.json()["project"]
    assert restored["id"] != project["id"]
    assert restored["name"] == "Archive source (2)"
    context = client.get(f"/api/projects/{restored['id']}/context").json()
    [restored_file] = context["data_files"]
    assert restored_file["id"] != file["id"]
    assert restored_file["name"] == file["name"]
    assert client.get(f"/api/data-files/{restored_file['id']}/content").content == contents
    [restored_pipeline] = context["pipelines"]
    assert restored_pipeline["id"] != pipeline["id"]
    details = client.get(f"/api/pipelines/{restored_pipeline['id']}").json()
    [block] = details["definition"]["blocks"]
    [original] = pipeline["definition"]["blocks"]
    assert block["block_version"] == original["block_version"]
    assert block["position"] == original["position"]
    assert block["config"]["file_id"] == restored_file["id"]


def test_archive_errors_leave_no_partial_project(client: TestClient, source) -> None:
    project, file, _, contents = source
    exported = client.get(f"/api/projects/{project['id']}/export").content
    before = client.get("/api/projects").json()
    directory = DataFileStore().root
    directories = set(directory.iterdir())

    cases = [
        (b"not a zip", "Could not read the project ZIP"),
        (
            _modified_zip(exported, lambda manifest, _: manifest.update(version=99)),
            "Unsupported project archive version 99",
        ),
        (
            _modified_zip(exported, lambda _, entries: entries.update({"../unsafe": b"extra"})),
            "entries not listed",
        ),
        (
            _modified_zip(
                exported,
                lambda _, entries: entries.update({f"files/{file['id']}": b"?" * len(contents)}),
            ),
            "checksum verification",
        ),
    ]
    for archive, message in cases:
        response = client.post("/api/projects/import", content=archive)
        assert response.status_code == 422, response.text
        assert message in response.json()["detail"]
        assert client.get("/api/projects").json() == before
        assert set(directory.iterdir()) == directories

    duplicate = client.post(
        "/api/projects/import", params={"name": project["name"]}, content=exported
    )
    assert duplicate.status_code == 409


def test_saved_versions_are_not_overwritten_by_import_or_edit(client: TestClient, source) -> None:
    project, _, pipeline, _ = source
    path = f"/api/pipelines/{pipeline['id']}"
    definition = pipeline["definition"]
    definition["blocks"][0]["block_version"] = "old"
    assert client.put(path, json={"name": pipeline["name"], "definition": definition}).is_success
    report = client.post("/api/pipelines/validate", json=definition).json()
    assert [(issue["code"], issue["severity"]) for issue in report["issues"]] == [
        ("block_version_changed", "warning")
    ]

    del definition["blocks"][0]["block_version"]
    saved = client.put(path, json={"name": pipeline["name"], "definition": definition}).json()
    assert saved["definition"]["blocks"][0]["block_version"] == "old"
    exported = client.get(f"/api/projects/{project['id']}/export").content
    imported = client.post("/api/projects/import", content=exported)
    assert imported.status_code == 201
    assert "changed from old to" in imported.json()["warnings"][0]

    # An old database row has no trustworthy version to stamp on an ordinary save.
    with SessionLocal() as session:
        session.get_one(Pipeline, pipeline["id"]).definition = definition
        session.commit()
    saved = client.put(path, json={"name": pipeline["name"], "definition": definition}).json()
    assert saved["definition"]["blocks"][0].get("block_version") is None


def test_project_restore_warns_and_clears_missing_references(client: TestClient, source) -> None:
    project, _, pipeline, _ = source
    definition = pipeline["definition"]
    definition["blocks"][0]["config"]["file_id"] = "absent"
    definition["blocks"].append(
        {
            "id": "model",
            "block": "model.load",
            "config": {"artifact_id": "outside-project"},
        }
    )
    saved = client.put(
        f"/api/pipelines/{pipeline['id']}",
        json={"name": pipeline["name"], "definition": definition},
    )
    assert saved.status_code == 200
    exported = client.get(f"/api/projects/{project['id']}/export")
    imported = client.post("/api/projects/import", content=exported.content)
    assert imported.status_code == 201, imported.text
    warnings = imported.json()["warnings"]
    assert any("load: select a replacement" in warning for warning in warnings)
    assert any("model: regenerate and select" in warning for warning in warnings)
    imported_id = imported.json()["project"]["id"]
    [restored] = client.get(f"/api/projects/{imported_id}/pipelines").json()
    definition = client.get(f"/api/pipelines/{restored['id']}").json()["definition"]
    assert [block["config"] for block in definition["blocks"]] == [{}, {}]
