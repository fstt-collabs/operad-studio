"""Image and text preparation unit tests and stored-pipeline checks."""

import base64
import io
import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import torch
from fastapi.testclient import TestClient
from PIL import Image

from operad_studio.api.main import app
from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.deep_learning import run_load_checkpoint
from operad_studio.blocks.deep_learning_data import (
    run_fit_vocabulary,
    run_image_dataset,
    run_text_dataset,
)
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
    # Windows workers import the full ML stack before reporting any progress.
    deadline = time.monotonic() + 120
    while True:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        detail = response.json()
        # The run record can succeed before the worker watcher cleans up its PID file.
        if detail["status"] == "succeeded" and run_id not in app.state.supervisor._active:
            return {block["block"]: block["outputs"] for block in detail["blocks"]}
        assert detail["status"] not in {"failed", "cancelled"}, detail["blocks"]
        if time.monotonic() >= deadline:
            pytest.fail(f"run {run_id} did not finish before the deadline: {detail['blocks']}")
        time.sleep(0.05)


def _link(
    source: str, target: str, *, source_port: str = "data", target_port: str = "data"
) -> dict[str, dict[str, str]]:
    return {
        "source": {"block": source, "port": source_port},
        "target": {"block": target, "port": target_port},
    }


def _png(mode: str, size: tuple[int, int], color: int | tuple[int, int, int]) -> bytes:
    output = io.BytesIO()
    Image.new(mode, size, color).save(output, format="PNG")
    return output.getvalue()


def test_image_pipeline_prepares_data_and_trains_a_cnn(client: TestClient) -> None:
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
            "name": "Train an image CNN",
            "blocks": [
                {"id": "load", "block": "data.load_csv", "config": {"file_id": manifest}},
                {"id": "images", "block": "deep_learning.image_dataset", "config": config},
                {
                    "id": "train",
                    "block": "deep_learning.cnn_train",
                    "config": {"epochs": 1, "channels": [4]},
                },
                {"id": "restore", "block": "deep_learning.load_checkpoint"},
            ],
            "links": [
                _link("load", "images"),
                _link("images", "train"),
                _link("train", "restore", source_port="model_file", target_port="checkpoint"),
            ],
        },
    )
    assert outputs["images"]["data"] == {
        "kind": "tensor_dataset",
        "rows": 2,
        "features": {"shape": [2, 3, 3, 2], "dtype": "torch.float32"},
        "labeled": True,
    }
    ref = ArtifactRef.model_validate(outputs["train"]["model_file"])
    checkpoint = torch.load(io.BytesIO(app.state.artifact_store.read(ref)), weights_only=True)
    assert checkpoint["classes"] == ["black", "white"]
    assert checkpoint["image_channels"] == 3
    assert checkpoint["state_dict"]["conv.0.weight"].shape == (4, 3, 3, 3)
    assert outputs["restore"]["model"] == outputs["train"]["model"]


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


def test_text_pipeline_trains_a_transformer_with_a_saved_vocabulary(client: TestClient) -> None:
    project_id = _create_project(client, "text preparation")
    training = _upload(client, project_id, "train.csv", b"body\nFox fox hedgehog\nzebra bear\n")
    outputs = _run_pipeline(
        client,
        project_id,
        {
            "name": "Fit text vocabulary",
            "blocks": [
                {"id": "load", "block": "data.load_csv", "config": {"file_id": training}},
                {
                    "id": "fit",
                    "block": "deep_learning.fit_vocabulary",
                    "config": {"text_column": "body", "max_tokens": 5, "max_length": 3},
                },
            ],
            "links": [_link("load", "fit")],
        },
    )
    ref = ArtifactRef.model_validate(outputs["fit"]["vocabulary"])
    store = app.state.artifact_store
    assert store.get_metadata(ref).kind == "text.vocabulary"
    assert json.loads(store.read(ref)) == {
        "version": 1,
        "tokens": ["fox", "bear", "hedgehog"],
        "max_length": 3,
        "lowercase": True,
    }

    frame = pd.DataFrame({"text": ["FOX new", "bear, bear fox", ""], "label": [4, 9, 3]})
    config = {"label_column": "label"}
    value = run_text_dataset(
        config=config,
        inputs={"data": Dataset(frame), "vocabulary": ref},
        context=BlockContext(run_id="text-test", project_id=project_id, artifacts=store),
    )["data"]
    assert value.labels == (4, 9, 3)
    assert value.vocabulary_size == 5
    torch.testing.assert_close(value.features, torch.tensor([[2, 1, 0], [3, 1, 3], [0, 0, 0]]))
    assert value.attention_mask is not None
    torch.testing.assert_close(
        value.attention_mask,
        torch.tensor([[True, True, False], [True, True, True], [False, False, False]]),
    )

    records = frame.to_csv(index=False).encode()
    held_out = _upload(client, project_id, "held-out.csv", records)
    outputs = _run_pipeline(
        client,
        project_id,
        {
            "name": "Train a Transformer with a saved vocabulary",
            "blocks": [
                {
                    "id": "load",
                    "block": "data.load_csv",
                    "config": {"file_id": held_out, "text_columns": ["text"]},
                },
                {
                    "id": "vocabulary",
                    "block": "artifact.load",
                    "config": {"artifact_id": ref.id, "expected_kind": "text.vocabulary"},
                },
                {"id": "encode", "block": "deep_learning.text_dataset", "config": config},
                {
                    "id": "train",
                    "block": "deep_learning.transformer_train",
                    "config": {
                        "task": "classification",
                        "epochs": 1,
                        "d_model": 8,
                        "nhead": 2,
                        "num_layers": 1,
                        "dim_feedforward": 8,
                    },
                },
            ],
            "links": [
                _link("load", "encode"),
                _link("vocabulary", "encode", source_port="artifact", target_port="vocabulary"),
                _link("encode", "train"),
            ],
        },
    )
    assert outputs["encode"]["data"] == {
        "kind": "tensor_dataset",
        "rows": 3,
        "features": {"shape": [3, 3], "dtype": "torch.int64"},
        "attention_mask": {"shape": [3, 3], "dtype": "torch.bool"},
        "labeled": True,
        "vocabulary_size": 5,
    }
    model_ref = ArtifactRef.model_validate(outputs["train"]["model_file"])
    checkpoint = torch.load(io.BytesIO(store.read(model_ref)), weights_only=True)
    assert checkpoint["classes"] == [3, 4, 9]
    assert checkpoint["vocabulary_size"] == 5
    assert checkpoint["state_dict"]["embedding.weight"].shape == (5, 8)

    restored = run_load_checkpoint(
        config={},
        inputs={"checkpoint": model_ref},
        context=BlockContext(run_id="text-test", project_id=project_id, artifacts=store),
        log=lambda _: None,
    )["model"].estimator
    with torch.no_grad():
        logits = restored(value.features, attention_mask=value.attention_mask)
        changed_padding = value.features.masked_fill(~value.attention_mask, 4)
        torch.testing.assert_close(
            restored(changed_padding, attention_mask=value.attention_mask), logits
        )
    assert logits.shape == (3, 3)
    assert torch.isfinite(logits).all()


def test_text_blocks_reject_invalid_text_and_vocabulary(tmp_path: Path) -> None:
    context = BlockContext(
        run_id="text-test", block_id="fit", artifacts=ArtifactStore(tmp_path / "artifacts")
    )
    with pytest.raises(ValueError, match="requires a string at row 2"):
        run_fit_vocabulary(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"text": ["valid", None]}))},
            context=context,
        )
    with pytest.raises(ValueError, match="training text contains no tokens"):
        run_fit_vocabulary(
            config={}, inputs={"data": Dataset(pd.DataFrame({"text": [" "]}))}, context=context
        )

    data = Dataset(pd.DataFrame({"text": ["valid"]}))
    wrong_kind = context.emit_artifact(b"{}", kind="plot")
    with pytest.raises(ValueError, match=r"expected 'text\.vocabulary' artifact"):
        run_text_dataset(
            config={}, inputs={"data": data, "vocabulary": wrong_kind}, context=context
        )

    invalid = context.emit_artifact(
        b'{"version":1,"tokens":["a","a"],"max_length":3,"lowercase":true}', kind="text.vocabulary"
    )
    with pytest.raises(ValueError, match="invalid text vocabulary artifact"):
        run_text_dataset(config={}, inputs={"data": data, "vocabulary": invalid}, context=context)
