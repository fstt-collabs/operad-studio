"""Tests for CNN, Transformer, and checkpoint loading blocks."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import torch

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ARTIFACT,
    DATASET,
    MODEL,
    TENSOR_DATASET,
    Port,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.deep_learning import (
    CNN_TRAIN,
    LOAD_CHECKPOINT,
    TRANSFORMER_TRAIN,
    CnnTrainConfig,
    TransformerTrainConfig,
    run_cnn_train,
    run_load_checkpoint,
    run_mlp_predict,
    run_mlp_train,
    run_transformer_train,
)
from operad_studio.blocks.values import Dataset, Model, as_dataset


def _synthetic_regression_data(n: int = 30) -> Dataset:
    return Dataset(
        pd.DataFrame(
            {
                "f1": [float(i) / n for i in range(n)],
                "f2": [float(i % 4) / 4.0 for i in range(n)],
                "f3": [float((i * 2) % 5) / 5.0 for i in range(n)],
                "y": [float(i) / 10.0 for i in range(n)],
            }
        )
    )


def _synthetic_classification_data(n: int = 40) -> Dataset:
    return Dataset(
        pd.DataFrame(
            {
                "f1": [float(i) / n for i in range(n)],
                "f2": [float(i % 3) for i in range(n)],
                "label": [i % 3 for i in range(n)],
            }
        )
    )


# ---------------------------------------------------------------------------
# CNN block tests
# ---------------------------------------------------------------------------


def test_cnn_block_definition() -> None:
    assert CNN_TRAIN.id == "deep_learning.cnn_train"
    assert CNN_TRAIN.inputs == (
        Port(name="data", data_type=DATASET, alternative_types=(TENSOR_DATASET,)),
    )
    assert CNN_TRAIN.outputs == (
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    )
    assert set(CNN_TRAIN.config_schema["properties"]) == {
        "target",
        "features",
        "task",
        "channels",
        "kernel_size",
        "epochs",
        "learning_rate",
        "batch_size",
        "random_state",
    }


def test_cnn_train_config_defaults() -> None:
    cfg = CnnTrainConfig(target="y")
    assert cfg.channels == [16, 32]
    assert cfg.kernel_size == 3
    assert cfg.task == "classification"
    assert cfg.epochs == 30


def test_run_cnn_train_and_predict_regression(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-cnn-1", block_id="cnn", artifacts=store)
    data = _synthetic_regression_data()
    logs: list[str] = []

    res = run_cnn_train(
        config={"target": "y", "task": "regression", "epochs": 5, "channels": [8, 16]},
        inputs={"data": data},
        context=context,
        log=logs.append,
    )

    model = res["model"]
    ref = res["model_file"]
    assert isinstance(model, Model)
    assert model.artifact == ref

    checkpoint = torch.load(io.BytesIO(store.read(ref)), weights_only=False)
    assert checkpoint["model_type"] == "cnn"
    assert checkpoint["task"] == "regression"
    assert "state_dict" in checkpoint

    pred_res = run_mlp_predict(
        config={"prediction_column": "cnn_pred"},
        inputs={"model": model, "data": data},
        log=lambda _: None,
    )
    pred_df = as_dataset(pred_res["data"]).frame
    assert "cnn_pred" in pred_df.columns
    assert len(pred_df) == len(data.frame)


def test_run_cnn_train_classification(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-cnn-2", block_id="cnn", artifacts=store)
    data = _synthetic_classification_data()

    res = run_cnn_train(
        config={"target": "label", "task": "classification", "epochs": 3, "channels": [8]},
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )

    checkpoint = torch.load(io.BytesIO(store.read(res["model_file"])), weights_only=False)
    assert checkpoint["model_type"] == "cnn"
    assert checkpoint["task"] == "classification"
    assert checkpoint["n_outputs"] == 3


# ---------------------------------------------------------------------------
# Transformer block tests
# ---------------------------------------------------------------------------


def test_transformer_block_definition() -> None:
    assert TRANSFORMER_TRAIN.id == "deep_learning.transformer_train"
    assert TRANSFORMER_TRAIN.inputs == (
        Port(name="data", data_type=DATASET, alternative_types=(TENSOR_DATASET,)),
    )
    assert TRANSFORMER_TRAIN.outputs == (
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    )
    assert set(TRANSFORMER_TRAIN.config_schema["properties"]) == {
        "target",
        "features",
        "task",
        "d_model",
        "nhead",
        "num_layers",
        "dim_feedforward",
        "activation",
        "epochs",
        "learning_rate",
        "batch_size",
        "random_state",
    }


def test_transformer_train_config_defaults() -> None:
    cfg = TransformerTrainConfig(target="y")
    assert cfg.d_model == 64
    assert cfg.nhead == 4
    assert cfg.num_layers == 2
    assert cfg.task == "regression"


def test_run_transformer_train_and_predict(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-tf-1", block_id="tf", artifacts=store)
    data = _synthetic_regression_data()

    res = run_transformer_train(
        config={
            "target": "y",
            "task": "regression",
            "epochs": 3,
            "d_model": 16,
            "nhead": 2,
            "num_layers": 1,
            "dim_feedforward": 32,
        },
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )

    model = res["model"]
    ref = res["model_file"]
    checkpoint = torch.load(io.BytesIO(store.read(ref)), weights_only=False)
    assert checkpoint["model_type"] == "transformer"
    assert checkpoint["d_model"] == 16

    pred_res = run_mlp_predict(
        config={"prediction_column": "tf_pred"},
        inputs={"model": model, "data": data},
        log=lambda _: None,
    )
    pred_df = as_dataset(pred_res["data"]).frame
    assert "tf_pred" in pred_df.columns


# ---------------------------------------------------------------------------
# Checkpoint loader tests
# ---------------------------------------------------------------------------


def test_load_checkpoint_block_definition() -> None:
    assert LOAD_CHECKPOINT.id == "deep_learning.load_checkpoint"
    assert LOAD_CHECKPOINT.inputs == (Port(name="checkpoint", data_type=ARTIFACT),)
    assert LOAD_CHECKPOINT.outputs == (Port(name="model", data_type=MODEL),)


def test_run_load_checkpoint_cnn_roundtrip(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-rt-1", block_id="cnn", artifacts=store)
    data = _synthetic_regression_data()

    trained = run_cnn_train(
        config={"target": "y", "task": "regression", "epochs": 2, "channels": [8]},
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )
    ref = trained["model_file"]

    restored = run_load_checkpoint(
        config={},
        inputs={"checkpoint": ref},
        context=context,
        log=lambda _: None,
    )
    restored_model = restored["model"]
    assert isinstance(restored_model, Model)
    assert restored_model.artifact == ref

    # Inference with restored model matches inference with original model
    pred_orig = run_mlp_predict(
        config={"prediction_column": "p"},
        inputs={"model": trained["model"], "data": data},
        log=lambda _: None,
    )
    pred_rest = run_mlp_predict(
        config={"prediction_column": "p"},
        inputs={"model": restored_model, "data": data},
        log=lambda _: None,
    )
    assert (
        as_dataset(pred_orig["data"]).frame["p"].tolist()
        == as_dataset(pred_rest["data"]).frame["p"].tolist()
    )


def test_run_load_checkpoint_mlp_roundtrip(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-rt-2", block_id="mlp", artifacts=store)
    data = _synthetic_regression_data()

    trained = run_mlp_train(
        config={"target": "y", "epochs": 2, "hidden_layers": [8]},
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )
    ref = trained["model_file"]

    restored = run_load_checkpoint(
        config={},
        inputs={"checkpoint": ref},
        context=context,
        log=lambda _: None,
    )
    assert isinstance(restored["model"], Model)


def test_run_load_checkpoint_rejects_invalid_artifact(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    bad_ref = store.write(b"not a checkpoint", kind="torch.checkpoint", block="b", run="r")
    context = BlockContext(run_id="run-err", block_id="load", artifacts=store)

    with pytest.raises((ValueError, RuntimeError, KeyError)):
        run_load_checkpoint(
            config={},
            inputs={"checkpoint": bad_ref},
            context=context,
            log=lambda _: None,
        )


def _touch_marker(path: str) -> None:
    Path(path).touch()


class _MarkerPayload:
    """Pickle payload that creates a file while it is being unpickled."""

    def __init__(self, path: str) -> None:
        self.path = path

    def __reduce__(self) -> tuple[Any, tuple[str]]:
        return (_touch_marker, (self.path,))


def test_run_load_checkpoint_does_not_execute_artifact_payload(tmp_path: Any) -> None:
    marker = tmp_path / "executed"
    payload = io.BytesIO()
    torch.save({"state_dict": {}, "payload": _MarkerPayload(str(marker))}, payload)
    store = ArtifactStore(tmp_path / "artifacts")
    ref = store.write(payload.getvalue(), kind="torch.checkpoint", block="b", run="r")
    context = BlockContext(run_id="run-unsafe", block_id="load", artifacts=store)

    with pytest.raises(ValueError, match="not a valid deep learning checkpoint"):
        run_load_checkpoint(
            config={},
            inputs={"checkpoint": ref},
            context=context,
            log=lambda _: None,
        )
    assert not marker.exists()


def test_cnn_train_handles_trailing_batch_of_one(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-small-batch", block_id="cnn", artifacts=store)
    data = _synthetic_regression_data(33)

    result = run_cnn_train(
        config={
            "target": "y",
            "task": "regression",
            "epochs": 1,
            "channels": [8],
            "batch_size": 32,
        },
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )
    assert isinstance(result["model"], Model)


@pytest.mark.parametrize(
    ("train_fn", "extra_config"),
    [(run_mlp_train, {"hidden_layers": [8]}), (run_cnn_train, {"channels": [8]})],
)
def test_classification_labels_survive_checkpoint_roundtrip(
    tmp_path: Any, train_fn: Any, extra_config: dict[str, Any]
) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    context = BlockContext(run_id="run-labels", block_id="train", artifacts=store)
    data = Dataset(
        pd.DataFrame(
            {
                "f1": [float(i) / 40 for i in range(40)],
                "label": ["cat" if i % 2 else "dog" for i in range(40)],
            }
        )
    )
    trained = train_fn(
        config={"target": "label", "task": "classification", "epochs": 2, **extra_config},
        inputs={"data": data},
        context=context,
        log=lambda _: None,
    )
    restored = run_load_checkpoint(
        config={},
        inputs={"checkpoint": trained["model_file"]},
        context=context,
        log=lambda _: None,
    )

    for model in (trained["model"], restored["model"]):
        result = run_mlp_predict(
            config={"prediction_column": "prediction"},
            inputs={"model": model, "data": data},
            log=lambda _: None,
        )
        predictions = as_dataset(result["data"]).frame["prediction"]
        assert set(predictions.unique()) <= {"cat", "dog"}


def test_deep_learning_runners_registered() -> None:
    registry = builtin_runner_registry()
    for block_id in (
        "deep_learning.mlp_train",
        "deep_learning.mlp_predict",
        "deep_learning.cnn_train",
        "deep_learning.transformer_train",
        "deep_learning.load_checkpoint",
    ):
        assert block_id in registry
        assert registry.accepts_log(block_id)


def _dl_context(tmp_path: Path, block_id: str = "dl") -> BlockContext:
    return BlockContext(
        run_id="run-dl", block_id=block_id, artifacts=ArtifactStore(tmp_path / "artifacts")
    )


def test_cnn_rejects_non_finite_features(tmp_path: Path) -> None:
    data = _synthetic_regression_data()
    data.frame.loc[0, "f1"] = float("nan")

    with pytest.raises(ValueError, match="non-finite"):
        run_cnn_train(
            config={"target": "y", "task": "regression", "epochs": 1},
            inputs={"data": data},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )


def test_mlp_rejects_target_as_feature_and_single_class(tmp_path: Path) -> None:
    data = _synthetic_classification_data()
    with pytest.raises(ValueError, match="cannot also be a feature"):
        run_mlp_train(
            config={
                "target": "label",
                "task": "classification",
                "features": ["f1", "label"],
                "epochs": 1,
            },
            inputs={"data": data},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )

    single = _synthetic_classification_data()
    single.frame["label"] = 1
    with pytest.raises(ValueError, match="at least two classes"):
        run_mlp_train(
            config={"target": "label", "task": "classification", "epochs": 1},
            inputs={"data": single},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )


def test_mlp_rejects_missing_classification_labels(tmp_path: Path) -> None:
    data = _synthetic_classification_data()
    data.frame.loc[0, "label"] = float("nan")

    with pytest.raises(ValueError, match="missing values"):
        run_mlp_train(
            config={"target": "label", "task": "classification", "epochs": 1},
            inputs={"data": data},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )


def test_transformer_config_requires_d_model_divisible_by_nhead() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="divisible"):
        TransformerTrainConfig.model_validate({"target": "y", "d_model": 65, "nhead": 4})


def test_cnn_config_rejects_empty_or_non_positive_channels() -> None:
    from pydantic import ValidationError

    for channels in ([], [0], [-2]):
        with pytest.raises(ValidationError):
            CnnTrainConfig.model_validate({"target": "y", "channels": channels})


@pytest.mark.parametrize(
    ("train", "architecture"),
    [
        (run_mlp_train, {"hidden_layers": [8]}),
        (run_transformer_train, {"d_model": 8, "nhead": 2, "num_layers": 1}),
    ],
)
def test_training_is_reproducible_with_random_state(
    tmp_path: Path, train: Any, architecture: dict[str, Any]
) -> None:
    def weights() -> list[torch.Tensor]:
        result = train(
            config={
                "target": "y",
                "task": "regression",
                "epochs": 2,
                "random_state": 7,
                **architecture,
            },
            inputs={"data": _synthetic_regression_data()},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )
        model = result["model"]
        assert isinstance(model, Model)
        return [parameter.detach().clone() for parameter in model.estimator.parameters()]

    assert all(torch.equal(left, right) for left, right in zip(weights(), weights(), strict=True))


def test_mlp_predict_rejects_model_without_feature_metadata() -> None:
    import torch.nn as nn

    bare = nn.Sequential(nn.Linear(2, 1))
    data = Dataset(pd.DataFrame({"f1": [1.0], "f2": [2.0], "y": [3.0]}))

    with pytest.raises(ValueError, match="no training feature metadata"):
        run_mlp_predict(
            config={},
            inputs={"model": Model(bare), "data": data},
            log=lambda _: None,
        )


def test_mlp_rejects_non_primitive_class_labels(tmp_path: Path) -> None:
    data = _synthetic_classification_data()
    data.frame["label"] = pd.to_datetime(data.frame["label"], unit="s")

    with pytest.raises(ValueError, match="unsupported class label"):
        run_mlp_train(
            config={"target": "label", "task": "classification", "epochs": 1},
            inputs={"data": data},
            context=_dl_context(tmp_path),
            log=lambda _: None,
        )


def test_load_checkpoint_rejects_incomplete_state_dict(tmp_path: Path) -> None:
    context = _dl_context(tmp_path)
    buf = io.BytesIO()
    torch.save({"state_dict": {}}, buf)
    ref = context.emit_artifact(buf.getvalue(), kind="torch.checkpoint")

    with pytest.raises(ValueError, match="not a valid deep learning checkpoint"):
        run_load_checkpoint(
            config={}, inputs={"checkpoint": ref}, context=context, log=lambda _: None
        )
