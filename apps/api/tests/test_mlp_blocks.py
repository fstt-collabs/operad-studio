"""Tests for the tabular MLP training and inference blocks."""

from __future__ import annotations

import io
from typing import Any
from uuid import uuid4

import pandas as pd
import pytest
import torch
import torch.nn as nn
from pydantic import ValidationError

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ARTIFACT,
    DATASET,
    MODEL,
    Port,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.deep_learning import (
    DEEP_LEARNING_BLOCKS,
    MLP_PREDICT,
    MLP_TRAIN,
    MlpPredictConfig,
    MlpTrainConfig,
    run_mlp_predict,
    run_mlp_train,
)
from operad_studio.blocks.values import Dataset, Model, as_dataset
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


# ---------------------------------------------------------------------------
# Small synthetic datasets
# ---------------------------------------------------------------------------


def _regression_frame(n: int = 30) -> pd.DataFrame:
    """Simple dataset: y ≈ 2*x1 + x2."""
    return pd.DataFrame(
        {
            "x1": [float(i) / n for i in range(n)],
            "x2": [float(i % 5) / 5.0 for i in range(n)],
            "y": [2.0 * (i / n) + (i % 5) / 5.0 for i in range(n)],
        }
    )


def _classification_frame(n: int = 40) -> pd.DataFrame:
    """Simple binary classification dataset with integer labels."""
    return pd.DataFrame(
        {
            "a": [float(i) / n for i in range(n)],
            "b": [float(i % 3) for i in range(n)],
            "label": [i % 2 for i in range(n)],
        }
    )


def _string_classification_frame(n: int = 40) -> pd.DataFrame:
    """Binary classification dataset with *string* labels (cat/dog)."""
    return pd.DataFrame(
        {
            "a": [float(i) / n for i in range(n)],
            "b": [float(i % 3) for i in range(n)],
            "label": ["cat" if i % 2 == 0 else "dog" for i in range(n)],
        }
    )


# ---------------------------------------------------------------------------
# Block definition tests
# ---------------------------------------------------------------------------


def test_mlp_block_definitions() -> None:
    ids = [block.id for block in DEEP_LEARNING_BLOCKS]
    assert "deep_learning.mlp_train" in ids
    assert "deep_learning.mlp_predict" in ids

    # Ports
    assert MLP_TRAIN.inputs == (Port(name="data", data_type=DATASET),)
    assert MLP_TRAIN.outputs == (
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    )
    assert MLP_PREDICT.inputs == (
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
    )
    assert MLP_PREDICT.outputs == (Port(name="data", data_type=DATASET),)

    # Human-facing metadata present
    for block in DEEP_LEARNING_BLOCKS:
        assert block.name and block.version and block.description

    # Config schema fields
    assert set(MLP_TRAIN.config_schema["properties"]) == {
        "target",
        "features",
        "task",
        "hidden_layers",
        "activation",
        "epochs",
        "learning_rate",
        "batch_size",
        "random_state",
    }
    assert set(MLP_PREDICT.config_schema["properties"]) == {"prediction_column"}


def test_mlp_runners_opt_into_context_and_logging() -> None:
    registry = builtin_runner_registry()
    assert registry.accepts_context("deep_learning.mlp_train")
    assert registry.accepts_log("deep_learning.mlp_train")
    assert not registry.accepts_context("deep_learning.mlp_predict")
    assert registry.accepts_log("deep_learning.mlp_predict")


def test_mlp_blocks_in_builtin_registry() -> None:
    registry = builtin_runner_registry()
    assert "deep_learning.mlp_train" in registry
    assert "deep_learning.mlp_predict" in registry


# ---------------------------------------------------------------------------
# Config model validation
# ---------------------------------------------------------------------------


def test_mlp_train_config_defaults() -> None:
    cfg = MlpTrainConfig(target="y")
    assert cfg.features == []
    assert cfg.task == "regression"
    assert cfg.hidden_layers == [64, 32]
    assert cfg.activation == "relu"
    assert cfg.epochs == 50
    assert cfg.learning_rate == pytest.approx(1e-3)
    assert cfg.batch_size == 32


def test_mlp_train_config_rejects_empty_target() -> None:
    with pytest.raises(ValidationError):
        MlpTrainConfig(target="")


def test_mlp_train_config_rejects_zero_or_negative_hidden_layer_size() -> None:
    with pytest.raises(ValidationError):
        MlpTrainConfig(target="y", hidden_layers=[64, 0])
    with pytest.raises(ValidationError):
        MlpTrainConfig(target="y", hidden_layers=[-8])


def test_mlp_predict_config_defaults() -> None:
    cfg = MlpPredictConfig()
    assert cfg.prediction_column == "prediction"


# ---------------------------------------------------------------------------
# Training runner
# ---------------------------------------------------------------------------


def test_run_mlp_train_regression(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = Dataset(_regression_frame())
    logs: list[str] = []

    produced = run_mlp_train(
        config={"target": "y", "epochs": 5, "hidden_layers": [8]},
        inputs={"data": frame},
        context=context,
        log=logs.append,
    )

    model = produced["model"]
    ref = produced["model_file"]

    assert isinstance(model, Model)
    assert model.artifact == ref
    assert model.as_record()["estimator"] == "Sequential"

    # Checkpoint is loadable.
    checkpoint = torch.load(io.BytesIO(store.read(ref)), weights_only=False)
    assert checkpoint["task"] == "regression"
    assert checkpoint["n_outputs"] == 1
    assert checkpoint["feature_cols"] == ["x1", "x2"]
    assert isinstance(checkpoint["state_dict"], dict)

    assert any("epoch" in msg for msg in logs)
    assert any("checkpoint" in msg for msg in logs)


def test_run_mlp_train_classification(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = Dataset(_classification_frame())
    logs: list[str] = []

    produced = run_mlp_train(
        config={"target": "label", "task": "classification", "epochs": 3, "hidden_layers": [4]},
        inputs={"data": frame},
        context=context,
        log=logs.append,
    )

    checkpoint = torch.load(io.BytesIO(store.read(produced["model_file"])), weights_only=False)
    assert checkpoint["task"] == "classification"
    assert checkpoint["n_outputs"] == 2  # binary → 2 output units
    assert set(checkpoint["classes"]) == {0, 1}


def test_run_mlp_train_explicit_features(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = Dataset(_regression_frame())

    produced = run_mlp_train(
        config={"target": "y", "features": ["x1"], "epochs": 2, "hidden_layers": [4]},
        inputs={"data": frame},
        context=context,
        log=lambda _: None,
    )

    model = produced["model"]
    first_linear = next(m for m in model.estimator.modules() if isinstance(m, nn.Linear))
    assert first_linear.in_features == 1  # only x1

    # Metadata attached to the net object
    assert model.estimator._mlp_feature_cols == ["x1"]


def test_run_mlp_train_rejects_missing_target(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", artifacts=store)
    frame = Dataset(_regression_frame())

    with pytest.raises(ValueError, match="missing columns"):
        run_mlp_train(
            config={"target": "nope"},
            inputs={"data": frame},
            context=context,
            log=lambda _: None,
        )


def test_run_mlp_train_rejects_non_dataset(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", artifacts=store)

    with pytest.raises(TypeError, match="expected a Dataset"):
        run_mlp_train(
            config={"target": "y"},
            inputs={"data": {"rows": []}},
            context=context,
            log=lambda _: None,
        )


def test_run_mlp_train_rejects_empty_dataset(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", artifacts=store)
    empty = Dataset(pd.DataFrame({"x": [], "y": []}))

    with pytest.raises(ValueError, match="empty dataset"):
        run_mlp_train(
            config={"target": "y"},
            inputs={"data": empty},
            context=context,
            log=lambda _: None,
        )


def test_run_mlp_train_rejects_non_finite_features(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", artifacts=store)
    frame = Dataset(pd.DataFrame({"x": [1.0, float("nan"), 3.0], "y": [1.0, 2.0, 3.0]}))

    with pytest.raises(ValueError, match="non-finite"):
        run_mlp_train(
            config={"target": "y"},
            inputs={"data": frame},
            context=context,
            log=lambda _: None,
        )


# ---------------------------------------------------------------------------
# Inference runner
# ---------------------------------------------------------------------------


def _make_trained_regression_model(tmp_path: Any) -> tuple[Model, Dataset]:
    """Return a trained regression model and an inference dataset (features only)."""
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = _regression_frame()
    dataset = Dataset(frame)
    produced = run_mlp_train(
        config={"target": "y", "epochs": 2, "hidden_layers": [4]},
        inputs={"data": dataset},
        context=context,
        log=lambda _: None,
    )
    # Inference dataset contains only the feature columns.
    inference_frame = pd.DataFrame(frame[["x1", "x2"]].copy())
    return produced["model"], Dataset(inference_frame)


def test_run_mlp_predict_appends_column(tmp_path: Any) -> None:
    model, dataset = _make_trained_regression_model(tmp_path)
    logs: list[str] = []

    produced = run_mlp_predict(
        config={"prediction_column": "pred"},
        inputs={"model": model, "data": dataset},
        log=logs.append,
    )

    result = as_dataset(produced["data"])
    assert "pred" in result.frame.columns
    assert len(result.frame) == len(dataset.frame)
    assert logs[0].startswith("predicted")


def test_run_mlp_predict_default_column_name(tmp_path: Any) -> None:
    model, dataset = _make_trained_regression_model(tmp_path)

    produced = run_mlp_predict(
        config={},
        inputs={"model": model, "data": dataset},
        log=lambda _: None,
    )

    assert "prediction" in as_dataset(produced["data"]).frame.columns


def test_run_mlp_predict_respects_explicit_feature_subset(tmp_path: Any) -> None:
    """Inference must use the feature columns from training, not the first n numeric cols."""
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = _regression_frame()
    dataset = Dataset(frame)

    # Train on x2 only (second column).
    produced = run_mlp_train(
        config={"target": "y", "features": ["x2"], "epochs": 2, "hidden_layers": [4]},
        inputs={"data": dataset},
        context=context,
        log=lambda _: None,
    )
    model = produced["model"]

    # Inference frame has x1 and x2; must feed only x2 (the training feature).
    inference_ds = Dataset(pd.DataFrame(frame[["x1", "x2"]].copy()))
    out = run_mlp_predict(
        config={"prediction_column": "pred"},
        inputs={"model": model, "data": inference_ds},
        log=lambda _: None,
    )
    assert "pred" in as_dataset(out["data"]).frame.columns
    assert model.estimator._mlp_feature_cols == ["x2"]


def test_run_mlp_predict_classification_string_labels_roundtrip(tmp_path: Any) -> None:
    """Predictions for string-label classification must return strings, not integer indices."""
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = _string_classification_frame()
    dataset = Dataset(frame)

    produced = run_mlp_train(
        config={"target": "label", "task": "classification", "epochs": 3, "hidden_layers": [4]},
        inputs={"data": dataset},
        context=context,
        log=lambda _: None,
    )
    model = produced["model"]

    inference_ds = Dataset(pd.DataFrame(frame[["a", "b"]].copy()))
    out = run_mlp_predict(
        config={"prediction_column": "pred"},
        inputs={"model": model, "data": inference_ds},
        log=lambda _: None,
    )
    result_frame = as_dataset(out["data"]).frame
    assert "pred" in result_frame.columns
    # Every prediction must be a string label, not a raw integer index.
    preds = result_frame["pred"].tolist()
    assert all(isinstance(p, str) for p in preds), f"expected str labels, got {preds[:5]}"
    assert all(p in {"cat", "dog"} for p in preds)


def test_run_mlp_predict_rejects_duplicate_prediction_column(tmp_path: Any) -> None:
    model, _ = _make_trained_regression_model(tmp_path)
    # Dataset already has a column named "prediction".
    ds = Dataset(pd.DataFrame({"x1": [1.0], "x2": [0.5], "prediction": [0.0]}))

    with pytest.raises(ValueError, match="already exists"):
        run_mlp_predict(
            config={"prediction_column": "prediction"},
            inputs={"model": model, "data": ds},
            log=lambda _: None,
        )


def test_run_mlp_predict_rejects_non_model(tmp_path: Any) -> None:
    _, dataset = _make_trained_regression_model(tmp_path)

    with pytest.raises(TypeError, match="expected a Model"):
        run_mlp_predict(
            config={},
            inputs={"model": "not a model", "data": dataset},
            log=lambda _: None,
        )


def test_run_mlp_predict_rejects_non_dataset(tmp_path: Any) -> None:
    model, _ = _make_trained_regression_model(tmp_path)

    with pytest.raises(TypeError, match="expected a Dataset"):
        run_mlp_predict(
            config={},
            inputs={"model": model, "data": {"rows": []}},
            log=lambda _: None,
        )


def test_run_mlp_predict_uses_training_columns_when_reordered(tmp_path: Any) -> None:
    """Extra or reordered numeric columns must not change which feature is fed in."""
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = Dataset(
        pd.DataFrame(
            {
                "x1": [0.0, 1.0, 2.0, 3.0],
                "x2": [3.0, 2.0, 1.0, 0.0],
                "y": [3.0, 2.0, 1.0, 0.0],
            }
        )
    )
    produced = run_mlp_train(
        config={"target": "y", "features": ["x2"], "epochs": 2, "hidden_layers": []},
        inputs={"data": frame},
        context=context,
        log=lambda _: None,
    )
    model = produced["model"]
    inference = Dataset(
        pd.DataFrame(
            {
                "x1": [0.0, 1.0, 2.0, 3.0],
                "extra": [5.0, 5.0, 5.0, 5.0],
                "x2": [3.0, 2.0, 1.0, 0.0],
            }
        )
    )

    out = as_dataset(
        run_mlp_predict(
            config={},
            inputs={"model": model, "data": inference},
            log=lambda _: None,
        )["data"]
    ).frame

    model.estimator.eval()
    with torch.no_grad():
        expected = (
            model.estimator(
                torch.from_numpy(inference.frame[["x2"]].to_numpy(dtype="float32").copy())
            )
            .squeeze(1)
            .numpy()
            .tolist()
        )
    assert out["prediction"].tolist() == pytest.approx(expected)


def test_mlp_pipeline_runs_through_the_executor(tmp_path: Any) -> None:
    """load_csv -> mlp_train -> mlp_predict works through the normal executor."""
    project = ProjectStore().create(f"mlp-{uuid4().hex}")
    csv = "x1,x2,y\n" + "".join(
        f"{i / 10},{i % 5 / 5},{2 * i / 10 + i % 5 / 5}\n" for i in range(12)
    )
    data_files = DataFileStore(root=tmp_path / "files")
    file_id = data_files.save(project.id, "data.csv", csv.encode()).id
    artifacts = ArtifactStore(tmp_path / "artifacts")

    definition = {
        "name": "mlp pipeline",
        "blocks": [
            {"id": "load", "block": "data.load_csv", "config": {"file_id": file_id}},
            {
                "id": "fit",
                "block": "deep_learning.mlp_train",
                "config": {"target": "y", "epochs": 2, "hidden_layers": [4]},
            },
            {"id": "predict", "block": "deep_learning.mlp_predict", "config": {}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "fit", "port": "data"},
            },
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "predict", "port": "data"},
            },
            {
                "source": {"block": "fit", "port": "model"},
                "target": {"block": "predict", "port": "model"},
            },
        ],
    }
    pipeline = PipelineManager(builtin_registry()).parse(definition)
    run = PipelineExecutor(builtin_runner_registry()).run(
        pipeline,
        context=BlockContext(
            run_id="mlp-executor-run",
            project_id=project.id,
            data_files=data_files,
            artifacts=artifacts,
        ),
    )

    assert run.status is RunStatus.SUCCEEDED
    assert [result.status for result in run.results] == [RunStatus.SUCCEEDED] * 3
    assert isinstance(run.results[1].outputs["model"], Model)
    assert run.results[1].outputs["model_file"].id
    predicted = as_dataset(run.results[2].outputs["data"]).frame
    assert list(predicted.columns) == ["x1", "x2", "y", "prediction"]
    assert len(predicted) == 12
