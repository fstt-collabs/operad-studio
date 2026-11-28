"""Tabular deep learning blocks backed by PyTorch.

Two blocks are shipped here:

``deep_learning.mlp_train``
    Fit a feed-forward MLP on a tabular ``Dataset``, emit the fitted network
    as a ``Model`` and persist a checkpoint artifact.

``deep_learning.mlp_predict``
    Run inference with a previously trained MLP, appending the predictions as
    a new column on the input ``Dataset``.  Feature columns and class labels are
    carried inside the live ``Model`` value so inference always uses the exact
    columns and label mapping that training established.

Both follow the same runner contract as the blocks in ``real.py``.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal

import pandas as pd
import torch
import torch.nn as nn
from pydantic import BaseModel, Field

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_artifact, as_dataset

LogSink = Callable[[str], None]

# ---------------------------------------------------------------------------
# Config models
# ---------------------------------------------------------------------------

PositiveInt = Annotated[int, Field(gt=0)]
"""Hidden-layer size that must be strictly positive."""


class MlpTrainConfig(BaseModel):
    """Configuration for the MLP training block."""

    target: str = Field(min_length=1, description="Column to predict.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to use. Empty means all numeric columns except the target.",
    )
    task: Literal["regression", "classification"] = Field(
        default="regression",
        description="Learning task. 'classification' uses cross-entropy loss.",
    )
    hidden_layers: list[PositiveInt] = Field(
        default_factory=lambda: [64, 32],
        description="Number of units in each hidden layer. Each size must be positive.",
    )
    activation: Literal["relu", "tanh", "gelu"] = Field(
        default="relu",
        description="Activation function applied between hidden layers.",
    )
    epochs: int = Field(default=50, ge=1, description="Number of full passes over the data.")
    learning_rate: float = Field(default=1e-3, gt=0.0, description="Adam optimiser learning rate.")
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")


class MlpPredictConfig(BaseModel):
    """Configuration for the MLP inference block."""

    prediction_column: str = Field(
        default="prediction",
        min_length=1,
        description="Name of the column appended to the output dataset.",
    )


class CnnTrainConfig(BaseModel):
    """Configuration for the 1D CNN training block."""

    target: str = Field(min_length=1, description="Column to predict.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to use. Empty means all numeric columns except the target.",
    )
    task: Literal["regression", "classification"] = Field(
        default="classification",
        description="Learning task.",
    )
    channels: list[int] = Field(
        default_factory=lambda: [16, 32],
        description="Filter channels for Conv1d layers.",
    )
    kernel_size: int = Field(
        default=3,
        ge=1,
        description="Kernel size for Conv1d filters.",
    )
    epochs: int = Field(default=30, ge=1, description="Number of full passes over the data.")
    learning_rate: float = Field(default=1e-3, gt=0.0, description="Adam optimiser learning rate.")
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")


class TransformerTrainConfig(BaseModel):
    """Configuration for the Transformer training block."""

    target: str = Field(min_length=1, description="Column to predict.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to use. Empty means all numeric columns except the target.",
    )
    task: Literal["regression", "classification"] = Field(
        default="regression",
        description="Learning task.",
    )
    d_model: int = Field(default=64, ge=8, description="Embedding dimension of transformer tokens.")
    nhead: int = Field(default=4, ge=1, description="Number of attention heads.")
    num_layers: int = Field(default=2, ge=1, description="Number of transformer encoder layers.")
    dim_feedforward: int = Field(default=128, ge=8, description="Dimension of feedforward network.")
    activation: Literal["relu", "gelu"] = Field(default="relu", description="Activation function.")
    epochs: int = Field(default=30, ge=1, description="Number of full passes over the data.")
    learning_rate: float = Field(default=1e-3, gt=0.0, description="Adam optimiser learning rate.")
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")


class LoadCheckpointConfig(BaseModel):
    """Configuration for restoring a model from a checkpoint."""


# ---------------------------------------------------------------------------
# Block definitions
# ---------------------------------------------------------------------------

MLP_TRAIN = BlockDefinition.from_config_model(
    id="deep_learning.mlp_train",
    name="Train tabular MLP",
    version="0.1.0",
    description="Fit a feed-forward neural network on tabular data and persist it as a checkpoint.",
    config_model=MlpTrainConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

MLP_PREDICT = BlockDefinition.from_config_model(
    id="deep_learning.mlp_predict",
    name="Predict with tabular MLP",
    version="0.1.0",
    description="Run inference with a trained MLP and append predictions to the dataset.",
    config_model=MlpPredictConfig,
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
    ),
    outputs=(Port(name="data", data_type=DATASET),),
)

CNN_TRAIN = BlockDefinition.from_config_model(
    id="deep_learning.cnn_train",
    name="Train 1D CNN",
    version="0.1.0",
    description="Fit a 1D CNN on tabular or sequence data and persist a checkpoint.",
    config_model=CnnTrainConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

TRANSFORMER_TRAIN = BlockDefinition.from_config_model(
    id="deep_learning.transformer_train",
    name="Train Transformer",
    version="0.1.0",
    description="Fit a transformer encoder model on tabular or sequence data.",
    config_model=TransformerTrainConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

LOAD_CHECKPOINT = BlockDefinition.from_config_model(
    id="deep_learning.load_checkpoint",
    name="Load model checkpoint",
    version="0.1.0",
    description="Restore a neural network model from a checkpoint artifact.",
    config_model=LoadCheckpointConfig,
    inputs=(Port(name="checkpoint", data_type=ARTIFACT),),
    outputs=(Port(name="model", data_type=MODEL),),
)

DEEP_LEARNING_BLOCKS: tuple[BlockDefinition, ...] = (
    MLP_TRAIN,
    MLP_PREDICT,
    CNN_TRAIN,
    TRANSFORMER_TRAIN,
    LOAD_CHECKPOINT,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ACTIVATIONS: dict[str, type[nn.Module]] = {
    "relu": nn.ReLU,
    "tanh": nn.Tanh,
    "gelu": nn.GELU,
}


def _build_net(
    n_inputs: int,
    n_outputs: int,
    hidden_layers: list[int],
    activation: str,
) -> nn.Sequential:
    """Return an ``nn.Sequential`` for a fully-connected MLP."""
    act_cls = _ACTIVATIONS[activation]
    layers: list[nn.Module] = []
    prev = n_inputs
    for size in hidden_layers:
        layers.append(nn.Linear(prev, size))
        layers.append(act_cls())
        prev = size
    layers.append(nn.Linear(prev, n_outputs))
    return nn.Sequential(*layers)


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


class Cnn1dNet(nn.Module):
    """1D Convolutional Neural Network for tabular features or sequences."""

    def __init__(
        self,
        n_features: int,
        channels: list[int],
        kernel_size: int,
        n_outputs: int,
        activation: str = "relu",
    ) -> None:
        super().__init__()
        self.n_features = n_features
        act_cls = _ACTIVATIONS.get(activation, nn.ReLU)
        layers: list[nn.Module] = []
        in_c = 1
        for out_c in channels:
            layers.append(nn.Conv1d(in_c, out_c, kernel_size=kernel_size, padding=kernel_size // 2))
            layers.append(nn.GroupNorm(1, out_c))
            layers.append(act_cls())
            in_c = out_c
        self.conv = nn.Sequential(*layers)
        self.pool = nn.AdaptiveAvgPool1d(1)
        self.fc = nn.Linear(in_c, n_outputs)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() == 2:
            x = x.unsqueeze(1)
        feat = self.conv(x)
        pooled = self.pool(feat).squeeze(-1)
        return self.fc(pooled)


class TransformerNet(nn.Module):
    """Transformer Encoder network for sequence or tabular data."""

    def __init__(
        self,
        n_features: int,
        d_model: int,
        nhead: int,
        num_layers: int,
        dim_feedforward: int,
        n_outputs: int,
        activation: str = "relu",
    ) -> None:
        super().__init__()
        self.n_features = n_features
        self.embedding = nn.Linear(1, d_model)
        self.pos_encoder = nn.Parameter(torch.randn(1, n_features, d_model) * 0.02)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            activation=activation,
            batch_first=True,
        )
        self.transformer_encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.fc = nn.Linear(d_model, n_outputs)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() == 2:
            x = x.unsqueeze(-1)
        h = self.embedding(x) + self.pos_encoder[:, : x.size(1), :]
        out = self.transformer_encoder(h)
        pooled = out.mean(dim=1)
        return self.fc(pooled)


def _attach_inference_metadata(
    net: nn.Module,
    *,
    feature_cols: list[str],
    classes: list[Any],
    task: str,
) -> None:
    """Carry training metadata on the net so inference restores the original labels."""
    if feature_cols:
        net.__dict__["_mlp_feature_cols"] = feature_cols
    net.__dict__["_mlp_classes"] = classes
    net.__dict__["_mlp_task"] = task


def _check_finite(arr: Any, label: str) -> None:
    """Raise ValueError if any element is NaN or Inf."""
    import numpy as np

    if not np.isfinite(arr).all():
        raise ValueError(f"{label} contains non-finite values (NaN or Inf)")


# ---------------------------------------------------------------------------
# Runners
# ---------------------------------------------------------------------------


def run_mlp_train(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Train a tabular MLP and emit the checkpoint as an artifact."""
    settings = MlpTrainConfig.model_validate(config)
    dataset = as_dataset(inputs["data"])
    frame = dataset.frame

    if len(frame) == 0:
        raise ValueError("cannot train on an empty dataset")

    # Resolve feature columns.
    _require_columns(frame, [settings.target])
    if settings.features:
        feature_cols = settings.features
        _require_columns(frame, feature_cols)
    else:
        feature_cols = [
            c for c in frame.select_dtypes(include="number").columns if c != settings.target
        ]
    if not feature_cols:
        raise ValueError("no numeric feature columns found")

    x_np = frame[feature_cols].to_numpy(dtype="float32").copy()
    _check_finite(x_np, "feature matrix")
    y_series = frame[settings.target]

    # Determine output size and loss function.
    if settings.task == "classification":
        classes: list[Any] = sorted(y_series.unique().tolist())
        label_to_idx = {label: i for i, label in enumerate(classes)}
        y_tensor = torch.tensor([label_to_idx[val] for val in y_series], dtype=torch.int64)
        n_outputs = len(classes)
        criterion: nn.Module = nn.CrossEntropyLoss()
    else:
        classes = []
        y_np = y_series.to_numpy(dtype="float32").copy()
        _check_finite(y_np, "target column")
        y_tensor = torch.from_numpy(y_np).unsqueeze(1)
        n_outputs = 1
        criterion = nn.MSELoss()

    x_tensor = torch.from_numpy(x_np)
    n_samples = len(x_tensor)

    net = _build_net(len(feature_cols), n_outputs, settings.hidden_layers, settings.activation)
    net.__dict__["n_features"] = len(feature_cols)
    optimiser = torch.optim.Adam(net.parameters(), lr=settings.learning_rate)

    net.train()
    for epoch in range(settings.epochs):
        perm = torch.randperm(n_samples)
        epoch_loss = 0.0
        n_batches = 0
        for start in range(0, n_samples, settings.batch_size):
            idx = perm[start : start + settings.batch_size]
            xb = x_tensor[idx]
            yb = y_tensor[idx]
            optimiser.zero_grad()
            out = net(xb)
            loss = criterion(out, yb)
            loss.backward()
            optimiser.step()
            epoch_loss += loss.item()
            n_batches += 1
        if (epoch + 1) % max(1, settings.epochs // 5) == 0 or epoch == settings.epochs - 1:
            avg = epoch_loss / n_batches if n_batches > 0 else math.nan
            log(f"epoch {epoch + 1}/{settings.epochs} loss={avg:.4f}")

    # Carry training metadata on the net object so inference can read it.
    _attach_inference_metadata(net, feature_cols=feature_cols, classes=classes, task=settings.task)

    # Serialise checkpoint.
    checkpoint: dict[str, Any] = {
        "model_type": "mlp",
        "state_dict": net.state_dict(),
        "feature_cols": feature_cols,
        "hidden_layers": settings.hidden_layers,
        "activation": settings.activation,
        "task": settings.task,
        "n_inputs": len(feature_cols),
        "n_outputs": n_outputs,
        "classes": classes,
    }
    buf = io.BytesIO()
    torch.save(checkpoint, buf)
    ref = context.emit_artifact(buf.getvalue(), kind="torch.checkpoint")
    log(f"saved MLP checkpoint as {ref.id}")

    return {"model": Model(net, artifact=ref), "model_file": ref}


def run_cnn_train(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Train a 1D CNN and emit the checkpoint as an artifact."""
    settings = CnnTrainConfig.model_validate(config)
    dataset = as_dataset(inputs["data"])
    frame = dataset.frame

    _require_columns(frame, [settings.target])
    if settings.features:
        feature_cols = settings.features
        _require_columns(frame, feature_cols)
    else:
        feature_cols = [
            c for c in frame.select_dtypes(include="number").columns if c != settings.target
        ]
    if not feature_cols:
        raise ValueError("no numeric feature columns found")

    x_np = frame[feature_cols].to_numpy(dtype="float32").copy()
    y_series = frame[settings.target]

    if settings.task == "classification":
        classes = sorted(y_series.unique().tolist())
        label_to_idx = {label: i for i, label in enumerate(classes)}
        y_tensor = torch.tensor([label_to_idx[val] for val in y_series], dtype=torch.int64)
        n_outputs = len(classes)
        criterion: nn.Module = nn.CrossEntropyLoss()
    else:
        classes = []
        y_tensor = torch.from_numpy(y_series.to_numpy(dtype="float32")).unsqueeze(1)
        n_outputs = 1
        criterion = nn.MSELoss()

    x_tensor = torch.from_numpy(x_np)
    n_samples = len(x_tensor)

    net = Cnn1dNet(
        n_features=len(feature_cols),
        channels=settings.channels,
        kernel_size=settings.kernel_size,
        n_outputs=n_outputs,
    )
    optimiser = torch.optim.Adam(net.parameters(), lr=settings.learning_rate)

    net.train()
    for epoch in range(settings.epochs):
        perm = torch.randperm(n_samples)
        epoch_loss = 0.0
        n_batches = 0
        for start in range(0, n_samples, settings.batch_size):
            idx = perm[start : start + settings.batch_size]
            xb = x_tensor[idx]
            yb = y_tensor[idx]
            optimiser.zero_grad()
            out = net(xb)
            loss = criterion(out, yb)
            loss.backward()
            optimiser.step()
            epoch_loss += loss.item()
            n_batches += 1
        if (epoch + 1) % max(1, settings.epochs // 5) == 0 or epoch == settings.epochs - 1:
            log(f"epoch {epoch + 1}/{settings.epochs} loss={epoch_loss / n_batches:.4f}")

    _attach_inference_metadata(net, feature_cols=feature_cols, classes=classes, task=settings.task)
    checkpoint: dict[str, Any] = {
        "model_type": "cnn",
        "state_dict": net.state_dict(),
        "feature_cols": feature_cols,
        "channels": settings.channels,
        "kernel_size": settings.kernel_size,
        "task": settings.task,
        "n_inputs": len(feature_cols),
        "n_outputs": n_outputs,
        "classes": classes,
    }
    buf = io.BytesIO()
    torch.save(checkpoint, buf)
    ref = context.emit_artifact(buf.getvalue(), kind="torch.checkpoint")
    log(f"saved CNN checkpoint as {ref.id}")

    return {"model": Model(net, artifact=ref), "model_file": ref}


def run_transformer_train(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Train a Transformer encoder model and emit the checkpoint as an artifact."""
    settings = TransformerTrainConfig.model_validate(config)
    dataset = as_dataset(inputs["data"])
    frame = dataset.frame

    _require_columns(frame, [settings.target])
    if settings.features:
        feature_cols = settings.features
        _require_columns(frame, feature_cols)
    else:
        feature_cols = [
            c for c in frame.select_dtypes(include="number").columns if c != settings.target
        ]
    if not feature_cols:
        raise ValueError("no numeric feature columns found")

    x_np = frame[feature_cols].to_numpy(dtype="float32").copy()
    y_series = frame[settings.target]

    if settings.task == "classification":
        classes = sorted(y_series.unique().tolist())
        label_to_idx = {label: i for i, label in enumerate(classes)}
        y_tensor = torch.tensor([label_to_idx[val] for val in y_series], dtype=torch.int64)
        n_outputs = len(classes)
        criterion: nn.Module = nn.CrossEntropyLoss()
    else:
        classes = []
        y_tensor = torch.from_numpy(y_series.to_numpy(dtype="float32")).unsqueeze(1)
        n_outputs = 1
        criterion = nn.MSELoss()

    x_tensor = torch.from_numpy(x_np)
    n_samples = len(x_tensor)

    net = TransformerNet(
        n_features=len(feature_cols),
        d_model=settings.d_model,
        nhead=settings.nhead,
        num_layers=settings.num_layers,
        dim_feedforward=settings.dim_feedforward,
        n_outputs=n_outputs,
        activation=settings.activation,
    )
    optimiser = torch.optim.Adam(net.parameters(), lr=settings.learning_rate)

    net.train()
    for epoch in range(settings.epochs):
        perm = torch.randperm(n_samples)
        epoch_loss = 0.0
        n_batches = 0
        for start in range(0, n_samples, settings.batch_size):
            idx = perm[start : start + settings.batch_size]
            xb = x_tensor[idx]
            yb = y_tensor[idx]
            optimiser.zero_grad()
            out = net(xb)
            loss = criterion(out, yb)
            loss.backward()
            optimiser.step()
            epoch_loss += loss.item()
            n_batches += 1
        if (epoch + 1) % max(1, settings.epochs // 5) == 0 or epoch == settings.epochs - 1:
            log(f"epoch {epoch + 1}/{settings.epochs} loss={epoch_loss / n_batches:.4f}")

    _attach_inference_metadata(net, feature_cols=feature_cols, classes=classes, task=settings.task)
    checkpoint: dict[str, Any] = {
        "model_type": "transformer",
        "state_dict": net.state_dict(),
        "feature_cols": feature_cols,
        "d_model": settings.d_model,
        "nhead": settings.nhead,
        "num_layers": settings.num_layers,
        "dim_feedforward": settings.dim_feedforward,
        "activation": settings.activation,
        "task": settings.task,
        "n_inputs": len(feature_cols),
        "n_outputs": n_outputs,
        "classes": classes,
    }
    buf = io.BytesIO()
    torch.save(checkpoint, buf)
    ref = context.emit_artifact(buf.getvalue(), kind="torch.checkpoint")
    log(f"saved Transformer checkpoint as {ref.id}")

    return {"model": Model(net, artifact=ref), "model_file": ref}


def run_load_checkpoint(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Restore a neural network Model from a checkpoint artifact."""
    ref = as_artifact(inputs["checkpoint"])
    raw_bytes = context.read_artifact(ref)
    try:
        checkpoint = torch.load(io.BytesIO(raw_bytes), weights_only=False)
    except Exception as exc:
        raise ValueError("artifact is not a valid deep learning checkpoint") from exc
    if not isinstance(checkpoint, dict) or "state_dict" not in checkpoint:
        raise ValueError("artifact is not a valid deep learning checkpoint")

    model_type = checkpoint.get("model_type", "mlp")
    net: nn.Module
    if model_type == "cnn":
        net = Cnn1dNet(
            n_features=checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", []))),
            channels=checkpoint.get("channels", [16, 32]),
            kernel_size=checkpoint.get("kernel_size", 3),
            n_outputs=checkpoint.get("n_outputs", 1),
        )
    elif model_type == "transformer":
        net = TransformerNet(
            n_features=checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", []))),
            d_model=checkpoint.get("d_model", 64),
            nhead=checkpoint.get("nhead", 4),
            num_layers=checkpoint.get("num_layers", 2),
            dim_feedforward=checkpoint.get("dim_feedforward", 128),
            n_outputs=checkpoint.get("n_outputs", 1),
            activation=checkpoint.get("activation", "relu"),
        )
    else:
        net = _build_net(
            n_inputs=checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", []))),
            n_outputs=checkpoint.get("n_outputs", 1),
            hidden_layers=checkpoint.get("hidden_layers", [64, 32]),
            activation=checkpoint.get("activation", "relu"),
        )

    net.__dict__["n_features"] = checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", [])))
    _attach_inference_metadata(
        net,
        feature_cols=checkpoint.get("feature_cols", []),
        classes=checkpoint.get("classes", []),
        task=checkpoint.get("task", ""),
    )
    net.load_state_dict(checkpoint["state_dict"])
    net.eval()
    log(f"restored {model_type} model from checkpoint {ref.id}")
    return {"model": Model(net, artifact=ref)}


def run_mlp_predict(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    log: LogSink,
) -> Mapping[str, Any]:
    """Append MLP predictions to the dataset, using training-time column metadata."""
    settings = MlpPredictConfig.model_validate(config)
    dataset = as_dataset(inputs["data"])

    model_value = inputs["model"]
    if not isinstance(model_value, Model):
        raise TypeError(f"expected a Model for the model port, got {type(model_value).__name__}")
    net = model_value.estimator
    if not isinstance(net, nn.Module):
        raise TypeError(f"expected an nn.Module estimator, got {type(net).__name__}")

    frame = dataset.frame.copy()

    # Guard: reject duplicate prediction column.
    if settings.prediction_column in frame.columns:
        raise ValueError(
            f"prediction_column {settings.prediction_column!r} already exists in the dataset"
        )

    # Resolve feature columns from training metadata when available.
    feature_cols: list[str] | None = getattr(net, "_mlp_feature_cols", None)
    classes: list[Any] = getattr(net, "_mlp_classes", [])

    if feature_cols is not None:
        _require_columns(frame, feature_cols)
    else:
        # Fallback: infer from n_features or the first Linear layer's weight shape.
        n_inputs = getattr(net, "n_features", None)
        if n_inputs is None:
            first_linear = next((m for m in net.modules() if isinstance(m, nn.Linear)), None)
            if first_linear is None:
                raise ValueError("model contains no Linear layer")
            n_inputs = first_linear.in_features
        numeric_cols = list(frame.select_dtypes(include="number").columns)
        if len(numeric_cols) < n_inputs:
            raise ValueError(
                f"model expects {n_inputs} numeric features but dataset has only "
                f"{len(numeric_cols)}"
            )
        feature_cols = numeric_cols[:n_inputs]

    x_tensor = torch.from_numpy(frame[feature_cols].to_numpy(dtype="float32").copy())
    net.eval()
    with torch.no_grad():
        out = net(x_tensor)

    # Determine task from metadata or heuristic.
    task: str = getattr(net, "_mlp_task", "")
    if not task:
        last_linear = None
        for m in net.modules():
            if isinstance(m, nn.Linear):
                last_linear = m
        task = (
            "classification"
            if (last_linear is not None and last_linear.out_features > 1)
            else "regression"
        )

    if task == "classification":
        indices = out.argmax(dim=1).numpy().tolist()
        if classes:
            preds: list[Any] = [classes[i] for i in indices]
        else:
            preds = indices
    else:
        preds = out.squeeze(1).numpy().tolist()

    frame[settings.prediction_column] = preds
    log(f"predicted {len(frame)} rows into column '{settings.prediction_column}'")
    return {"data": Dataset(frame)}


DEEP_LEARNING_RUNNERS: dict[str, BlockRunnerLike] = {
    "deep_learning.mlp_train": run_mlp_train,
    "deep_learning.mlp_predict": run_mlp_predict,
    "deep_learning.cnn_train": run_cnn_train,
    "deep_learning.transformer_train": run_transformer_train,
    "deep_learning.load_checkpoint": run_load_checkpoint,
}
