"""Image and text preparation unit tests and stored-pipeline checks."""

import base64
import io
import time
from typing import Any

import pandas as pd
import pytest
import torch
from fastapi.testclient import TestClient
from PIL import Image

from operad_studio.api.main import app
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.deep_learning_data import run_image_dataset
from operad_studio.blocks.values import Dataset
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


def _create_project(client: TestClient, name: str) -> str:
    project = client.post("/api/projects", json={"name": name})
    assert project.status_code == 201
    return project.json()["id"]


def _upload(client: TestClient, project_id: str, name: str, data: bytes) -> str:
    response = client.post(
        f"/api/projects/{project_id}/data-files",
        json={"name": name, "content": base64.b64encode(data).decode()},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _run_pipeline(
    client: TestClient, project_id: str, definition: dict[str, Any]
) -> dict[str, Any]:
    stored = client.post(
        f"/api/projects/{project_id}/pipelines",
        json={"name": definition["name"], "definition": definition},
    )
    assert stored.status_code == 201, stored.text
    started = client.post("/api/runs", json={"pipeline_id": stored.json()["id"]})
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    deadline = time.monotonic() + 30
    while True:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        detail = response.json()
        if detail["status"] == "succeeded":
            return {block["block"]: block["outputs"] for block in detail["blocks"]}
        assert detail["status"] not in {"failed", "cancelled"}, detail["blocks"]
        if time.monotonic() >= deadline:
            pytest.fail(f"run {run_id} did not finish before the deadline: {detail['blocks']}")
        time.sleep(0.05)


def _png(mode: str, size: tuple[int, int], color: int | tuple[int, int, int]) -> bytes:
    output = io.BytesIO()
    Image.new(mode, size, color).save(output, format="PNG")
    return output.getvalue()


def test_image_dataset_preserves_order_and_records_only_metadata(client: TestClient) -> None:
    project_id = _create_project(client, "image preparation")
    dark = _png("L", (3, 2), 0)
    light = _png("RGB", (2, 4), (255, 255, 255))
    dark_id = _upload(client, project_id, "dark.png", dark)
    light_id = _upload(client, project_id, "light.png", light)
    frame = pd.DataFrame({"file_id": [light_id, dark_id], "label": ["white", "black"]})
    config = {"width": 2, "height": 3, "label_column": "label"}

    value = run_image_dataset(
        config=config,
        inputs={"data": Dataset(frame)},
        context=BlockContext(
            run_id="image-test", project_id=project_id, data_files=app.state.data_file_store
        ),
    )["data"]
    assert value.labels == ("white", "black")
    torch.testing.assert_close(value.features[0], torch.ones(3, 3, 2))
    torch.testing.assert_close(value.features[1], torch.zeros(3, 3, 2))

    manifest = _upload(client, project_id, "images.csv", frame.to_csv(index=False).encode())
    outputs = _run_pipeline(
        client,
        project_id,
        {
            "name": "Prepare images",
            "blocks": [
                {"id": "load", "block": "data.load_csv", "config": {"file_id": manifest}},
                {"id": "images", "block": "deep_learning.image_dataset", "config": config},
            ],
            "links": [
                {
                    "source": {"block": "load", "port": "data"},
                    "target": {"block": "images", "port": "data"},
                }
            ],
        },
    )
    assert outputs["images"]["data"] == {
        "kind": "tensor_dataset",
        "rows": 2,
        "features": {"shape": [2, 3, 3, 2], "dtype": "torch.float32"},
        "labeled": True,
    }


def test_image_dataset_rejects_foreign_files_and_invalid_images(client: TestClient) -> None:
    project_id = _create_project(client, "image validation")
    other_id = _create_project(client, "foreign images")
    foreign = _upload(client, other_id, "foreign.png", b"invalid")
    corrupt = _upload(client, project_id, "corrupt.png", b"invalid")
    context = BlockContext(
        run_id="image-test", project_id=project_id, data_files=app.state.data_file_store
    )

    with pytest.raises(FileNotFoundError, match="unknown data file"):
        run_image_dataset(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"file_id": [foreign]}))},
            context=context,
        )
    with pytest.raises(ValueError, match=f"cannot decode image file '{corrupt}' at row 1"):
        run_image_dataset(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"file_id": [corrupt]}))},
            context=context,
        )
