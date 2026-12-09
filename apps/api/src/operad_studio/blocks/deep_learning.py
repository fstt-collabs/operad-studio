"""PyTorch training, checkpoint loading, and tabular prediction blocks."""

from __future__ import annotations

import io
import math
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from threading import Lock
from typing import Annotated, Any, Literal, Self

import pandas as pd
import torch
import torch.nn as nn
from pydantic import BaseModel, Field, JsonValue, model_validator

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL, TENSOR_DATASET
from operad_studio.blocks.values import Dataset, Model, TensorDataset, as_artifact, as_dataset

LogSink = Callable[[str], None]

_LOG_INTERVAL_SECONDS = 2.0
"""How often long training loops report progress.

Logging every ``epochs // 5`` epochs is fine for a fast fit but leaves a slow
one silent for minutes, and the run view has nothing to show. Reporting on a
wall-clock cadence keeps a running fit visibly alive regardless of its speed.
"""


class _ProgressLog:
    """Rate-limit progress lines so a slow training loop still reports.

    Each call to :meth:`maybe` logs when the interval has elapsed since the
    last line (or the last logged epoch), and :meth:`always` forces a line at a
    milestone. This keeps a fit that takes minutes from looking hung.
    """

    def __init__(self, log: LogSink, *, total: int) -> None:
        self._log = log
        self._total = total
        self._last = time.monotonic()
        self._last_epoch = 0

    def maybe(self, epoch: int, loss: float) -> None:
        now = time.monotonic()
        if now - self._last < _LOG_INTERVAL_SECONDS:
            return
        self._last = now
        self._last_epoch = epoch
        self._log(f"epoch {epoch}/{self._total} loss={loss:.4f}")

    def always(self, epoch: int, loss: float) -> None:
        self._last = time.monotonic()
        self._last_epoch = epoch
        self._log(f"epoch {epoch}/{self._total} loss={loss:.4f}")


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
        default=[64, 32],
        description="Number of units in each hidden layer. Each size must be positive.",
    )
    activation: Literal["relu", "tanh", "gelu"] = Field(
        default="relu",
        description="Activation function applied between hidden layers.",
    )
    epochs: int = Field(default=50, ge=1, description="Number of full passes over the data.")
    learning_rate: float = Field(
        default=1e-3, gt=0.0, allow_inf_nan=False, description="Adam optimiser learning rate."
    )
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Seed for reproducible training."
    )


class MlpPredictConfig(BaseModel):
    """Configuration for the MLP inference block."""

    prediction_column: str = Field(
        default="prediction",
        min_length=1,
        description="Name of the column appended to the output dataset.",
    )


_TABLE_INPUT: dict[str, JsonValue] = {"x-input-types": {"data": ["dataset"]}}
_TABLE_TARGET = {**_TABLE_INPUT, "x-required-when-visible": True}


class CnnTrainConfig(BaseModel):
    """Configuration for CNN training on tables or images."""

    target: str = Field(
        default="",
        description="Column to predict when training on a table.",
        json_schema_extra=_TABLE_TARGET,
    )
    features: list[str] = Field(
        default_factory=list,
        description="Table feature columns. Empty uses all numeric columns except the target.",
        json_schema_extra=_TABLE_INPUT,
    )
    task: Literal["regression", "classification"] = Field(
        default="classification",
        description="Learning task.",
    )
    channels: list[PositiveInt] = Field(
        default=[16, 32],
        min_length=1,
        description="Output channels for each convolution layer.",
    )
    kernel_size: int = Field(
        default=3,
        ge=1,
        description="Kernel size for convolution filters.",
    )
    epochs: int = Field(default=30, ge=1, description="Number of full passes over the data.")
    learning_rate: float = Field(
        default=1e-3, gt=0.0, allow_inf_nan=False, description="Adam optimiser learning rate."
    )
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Seed for reproducible training."
    )


class TransformerTrainConfig(BaseModel):
    """Configuration for the Transformer training block."""

    target: str = Field(
        default="",
        description="Column to predict when training on a table.",
        json_schema_extra=_TABLE_TARGET,
    )
    features: list[str] = Field(
        default_factory=list,
        description="Table feature columns. Empty uses all numeric columns except the target.",
        json_schema_extra=_TABLE_INPUT,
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
    learning_rate: float = Field(
        default=1e-3, gt=0.0, allow_inf_nan=False, description="Adam optimiser learning rate."
    )
    batch_size: int = Field(default=32, ge=1, description="Mini-batch size.")
    random_state: int | None = Field(
        default=None, ge=0, le=4294967295, description="Seed for reproducible training."
    )

    @model_validator(mode="after")
    def _d_model_divisible_by_nhead(self) -> Self:
        if self.d_model % self.nhead != 0:
            raise ValueError("d_model must be divisible by nhead")
        return self


class LoadCheckpointConfig(BaseModel):
    """Configuration for restoring a model from a checkpoint."""


# ---------------------------------------------------------------------------
# Block definitions
# ---------------------------------------------------------------------------

MLP_TRAIN = BlockDefinition.from_config_model(
    id="deep_learning.mlp_train",
    category="Deep learning",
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
    category="Deep learning",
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
    category="Deep learning",
    name="Train CNN",
    version="0.1.0",
    description="Fit a CNN on tabular features or a labeled image dataset and save a checkpoint.",
    config_model=CnnTrainConfig,
    inputs=(Port(name="data", data_type=DATASET, alternative_types=(TENSOR_DATASET,)),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

TRANSFORMER_TRAIN = BlockDefinition.from_config_model(
    id="deep_learning.transformer_train",
    category="Deep learning",
    name="Train Transformer",
    version="0.1.0",
    description="Fit a Transformer encoder on tabular features or a labeled text dataset.",
    config_model=TransformerTrainConfig,
    inputs=(Port(name="data", data_type=DATASET, alternative_types=(TENSOR_DATASET,)),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

LOAD_CHECKPOINT = BlockDefinition.from_config_model(
    id="deep_learning.load_checkpoint",
    category="Artifacts",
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


_PRIMITIVE_LABEL_TYPES = (str, int, float, bool)


def _resolve_feature_columns(frame: pd.DataFrame, target: str, features: list[str]) -> list[str]:
    if features:
        if len(set(features)) != len(features):
            raise ValueError("features contain duplicate column names")
        if target in features:
            raise ValueError(f"target column {target!r} cannot also be a feature")
        _require_columns(frame, features)
        return list(features)
    return [c for c in frame.select_dtypes(include="number").columns if c != target]


def _supported_classes(labels: pd.Series) -> list[Any]:
    """Class labels that are primitive scalars, so checkpoints can reload them."""
    if labels.isna().any():
        raise ValueError("training labels contain missing values")
    classes = labels.unique().tolist()
    for label in classes:
        if not isinstance(label, _PRIMITIVE_LABEL_TYPES) or (
            isinstance(label, float) and not math.isfinite(label)
        ):
            raise ValueError(
                f"unsupported class label {label!r}; "
                "labels must be strings, finite numbers, or booleans"
            )
    if len(classes) < 2:
        raise ValueError("classification training requires at least two classes")
    return sorted(classes, key=lambda label: (isinstance(label, str), label))


_TORCH_RNG_LOCK = Lock()


@contextmanager
def _training_rng(random_state: int | None) -> Iterator[torch.Generator]:
    """Seed CPU model operations in this scope and provide a shuffle generator."""
    # fork_rng saves and restores process-global state. Parallel blocks
    # must not initialize a model or run dropout inside another RNG scope.
    with _TORCH_RNG_LOCK:
        if random_state is None:
            seed = int(torch.empty((), dtype=torch.int64).random_().item())
            yield torch.Generator().manual_seed(seed)
        else:
            generator = torch.Generator().manual_seed(random_state)
            with torch.random.fork_rng(devices=[]):
                torch.random.set_rng_state(generator.get_state())
                yield generator


def _check_epoch_loss(average: float, epoch: int) -> None:
    if not math.isfinite(average):
        raise ValueError(
            f"training loss became non-finite at epoch {epoch}; "
            "lower the learning rate or check the features for missing values"
        )


def _tabular_training_data(
    data: Dataset, target: str, features: list[str]
) -> tuple[torch.Tensor, pd.Series, list[str]]:
    frame = data.frame
    if not target:
        raise ValueError("target column is required when training on a table")
    if frame.empty:
        raise ValueError("cannot train on an empty dataset")
    _require_columns(frame, [target])

    feature_cols = _resolve_feature_columns(frame, target, features)
    if not feature_cols:
        raise ValueError("no numeric feature columns found")

    labels = frame[target]
    if not isinstance(labels, pd.Series):
        raise ValueError(f"target column {target!r} must be unique")
    x = frame[feature_cols].to_numpy(dtype="float32").copy()
    _check_finite(x, "feature matrix")
    return torch.from_numpy(x), labels, feature_cols


def _tensor_labels(data: TensorDataset) -> pd.Series:
    if data.labels is None:
        raise ValueError("set label_column on the preparation block before training")
    return pd.Series(data.labels, dtype=object)


def _training_targets(
    labels: pd.Series, task: str
) -> tuple[torch.Tensor, list[Any], int, nn.Module]:
    if task == "classification":
        classes = _supported_classes(labels)
        label_to_idx = {label: i for i, label in enumerate(classes)}
        targets = torch.tensor([label_to_idx[label] for label in labels], dtype=torch.int64)
        return targets, classes, len(classes), nn.CrossEntropyLoss()

    y = labels.to_numpy(dtype="float32")
    _check_finite(y, "training labels")
    return torch.from_numpy(y).unsqueeze(1), [], 1, nn.MSELoss()


def _train_batches(
    net: nn.Module,
    features: torch.Tensor,
    targets: torch.Tensor,
    criterion: nn.Module,
    settings: CnnTrainConfig | TransformerTrainConfig,
    log: LogSink,
    *,
    attention_mask: torch.Tensor | None = None,
    generator: torch.Generator | None = None,
) -> None:
    optimiser = torch.optim.Adam(net.parameters(), lr=settings.learning_rate)
    n_samples = len(features)
    progress = _ProgressLog(log, total=settings.epochs)
    net.train()
    for epoch in range(settings.epochs):
        perm = torch.randperm(n_samples, generator=generator)
        epoch_loss = 0.0
        n_batches = 0
        for start in range(0, n_samples, settings.batch_size):
            idx = perm[start : start + settings.batch_size]
            optimiser.zero_grad()
            if attention_mask is None:
                out = net(features[idx])
            else:
                out = net(features[idx], attention_mask=attention_mask[idx])
            loss = criterion(out, targets[idx])
            loss.backward()
            optimiser.step()
            epoch_loss += loss.item()
            n_batches += 1
        average = epoch_loss / n_batches if n_batches > 0 else math.nan
        _check_epoch_loss(average, epoch + 1)
        if epoch == settings.epochs - 1:
            progress.always(epoch + 1, average)
        else:
            progress.maybe(epoch + 1, average)


def _convolution_stack(
    in_channels: int,
    channels: list[int],
    kernel_size: int,
    convolution: type[nn.Conv1d] | type[nn.Conv2d],
    activation: type[nn.Module],
) -> tuple[nn.Sequential, int]:
    layers: list[nn.Module] = []
    for out_channels in channels:
        layers.extend(
            (
                convolution(in_channels, out_channels, kernel_size, padding=kernel_size // 2),
                nn.GroupNorm(1, out_channels),
                activation(),
            )
        )
        in_channels = out_channels
    return nn.Sequential(*layers), in_channels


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
        self.conv, out_channels = _convolution_stack(
            1, channels, kernel_size, nn.Conv1d, _ACTIVATIONS.get(activation, nn.ReLU)
        )
        self.pool = nn.AdaptiveAvgPool1d(1)
        self.fc = nn.Linear(out_channels, n_outputs)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.dim() == 2:
            x = x.unsqueeze(1)
        feat = self.conv(x)
        pooled = self.pool(feat).squeeze(-1)
        return self.fc(pooled)


class Cnn2dNet(nn.Module):
    """CNN that convolves over image height and width."""

    def __init__(
        self,
        image_channels: int,
        channels: list[int],
        kernel_size: int,
        n_outputs: int,
    ) -> None:
        super().__init__()
        self.conv, out_channels = _convolution_stack(
            image_channels, channels, kernel_size, nn.Conv2d, nn.ReLU
        )
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.fc = nn.Linear(out_channels, n_outputs)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(self.pool(self.conv(x)).flatten(1))


class TransformerNet(nn.Module):
    """Transformer encoder with embeddings for text tokens or numeric features."""

    def __init__(
        self,
        n_features: int,
        d_model: int,
        nhead: int,
        num_layers: int,
        dim_feedforward: int,
        n_outputs: int,
        activation: str = "relu",
        vocabulary_size: int | None = None,
    ) -> None:
        super().__init__()
        self.n_features = n_features
        self.vocabulary_size = vocabulary_size
        self.embedding = (
            nn.Linear(1, d_model)
            if vocabulary_size is None
            else nn.Embedding(vocabulary_size, d_model, padding_idx=0)
        )
        self.pos_encoder = nn.Parameter(torch.randn(1, n_features, d_model) * 0.02)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            activation=activation,
            batch_first=True,
        )
        self.transformer_encoder = nn.TransformerEncoder(
            encoder_layer, num_layers=num_layers, enable_nested_tensor=vocabulary_size is None
        )
        self.fc = nn.Linear(d_model, n_outputs)

    def forward(
        self, x: torch.Tensor, *, attention_mask: torch.Tensor | None = None
    ) -> torch.Tensor:
        if self.vocabulary_size is None:
            if x.dim() == 2:
                x = x.unsqueeze(-1)
        elif attention_mask is None:
            attention_mask = x.ne(0)
        h = self.embedding(x) + self.pos_encoder[:, : x.size(1), :]
        if attention_mask is None:
            return self.fc(self.transformer_encoder(h).mean(dim=1))

        padding_mask = ~attention_mask
        # Give empty rows one attention key. Pooling still uses the original mask.
        padding_mask[:, 0] &= ~padding_mask.all(dim=1)
        out = self.transformer_encoder(h, src_key_padding_mask=padding_mask)
        out = out.masked_fill(~attention_mask.unsqueeze(-1), 0)
        lengths = attention_mask.sum(dim=1, keepdim=True).clamp_min(1)
        return self.fc(out.sum(dim=1) / lengths)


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
    feature_cols = _resolve_feature_columns(frame, settings.target, settings.features)
    if not feature_cols:
        raise ValueError("no numeric feature columns found")

    x_np = frame[feature_cols].to_numpy(dtype="float32").copy()
    _check_finite(x_np, "feature matrix")
    y_series = frame[settings.target]
    if not isinstance(y_series, pd.Series):
        raise ValueError(f"target column {settings.target!r} must be unique")

    # Determine output size and loss function.
    if settings.task == "classification":
        classes: list[Any] = _supported_classes(y_series)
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

    with _training_rng(settings.random_state) as generator:
        net = _build_net(len(feature_cols), n_outputs, settings.hidden_layers, settings.activation)
    net.__dict__["n_features"] = len(feature_cols)
    optimiser = torch.optim.Adam(net.parameters(), lr=settings.learning_rate)

    net.train()
    progress = _ProgressLog(log, total=settings.epochs)
    for epoch in range(settings.epochs):
        perm = torch.randperm(n_samples, generator=generator)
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
        average = epoch_loss / n_batches if n_batches > 0 else math.nan
        _check_epoch_loss(average, epoch + 1)
        if epoch == settings.epochs - 1:
            progress.always(epoch + 1, average)
        else:
            progress.maybe(epoch + 1, average)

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
    """Train a CNN on tabular features or images and emit a checkpoint."""
    settings = CnnTrainConfig.model_validate(config)
    data = inputs["data"]
    image_channels = None
    if isinstance(data, TensorDataset):
        x_tensor = data.features
        if x_tensor.ndim != 4 or x_tensor.numel() == 0 or data.attention_mask is not None:
            raise ValueError(
                "CNN tensor input requires a non-empty image batch shaped [N, C, H, W]"
            )
        image_channels = x_tensor.shape[1]
        x_tensor = x_tensor.float()
        labels = _tensor_labels(data)
        feature_cols = []
    else:
        x_tensor, labels, feature_cols = _tabular_training_data(
            as_dataset(data), settings.target, settings.features
        )
    y_tensor, classes, n_outputs, criterion = _training_targets(labels, settings.task)

    n_inputs = len(feature_cols) if image_channels is None else image_channels
    cnn = Cnn1dNet if image_channels is None else Cnn2dNet
    with _training_rng(settings.random_state) as generator:
        net = cnn(
            n_inputs,
            channels=settings.channels,
            kernel_size=settings.kernel_size,
            n_outputs=n_outputs,
        )
    _train_batches(net, x_tensor, y_tensor, criterion, settings, log, generator=generator)

    _attach_inference_metadata(net, feature_cols=feature_cols, classes=classes, task=settings.task)
    checkpoint: dict[str, Any] = {
        "model_type": "cnn",
        "state_dict": net.state_dict(),
        "feature_cols": feature_cols,
        "channels": settings.channels,
        "kernel_size": settings.kernel_size,
        "task": settings.task,
        "n_inputs": n_inputs,
        "n_outputs": n_outputs,
        "classes": classes,
    }
    if image_channels is not None:
        checkpoint["image_channels"] = image_channels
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
    """Train a Transformer on tabular features or text and emit a checkpoint."""
    settings = TransformerTrainConfig.model_validate(config)
    data = inputs["data"]
    attention_mask = None
    vocabulary_size = None
    if isinstance(data, TensorDataset):
        x_tensor = data.features
        vocabulary_size = data.vocabulary_size
        attention_mask = data.attention_mask
        if (
            x_tensor.ndim != 2
            or x_tensor.numel() == 0
            or x_tensor.dtype != torch.int64
            or attention_mask is None
            or attention_mask.dtype != torch.bool
            or vocabulary_size is None
            or vocabulary_size < 2
        ):
            raise ValueError(
                "Transformer tensor input requires a non-empty text dataset with token IDs, "
                "a boolean attention mask, and a vocabulary size"
            )
        if x_tensor.min().item() < 0 or x_tensor.max().item() >= vocabulary_size:
            raise ValueError("text dataset contains token IDs outside the vocabulary")
        labels = _tensor_labels(data)
        feature_cols = []
    else:
        x_tensor, labels, feature_cols = _tabular_training_data(
            as_dataset(data), settings.target, settings.features
        )
    y_tensor, classes, n_outputs, criterion = _training_targets(labels, settings.task)

    n_inputs = x_tensor.shape[1]
    with _training_rng(settings.random_state) as generator:
        net = TransformerNet(
            n_features=n_inputs,
            d_model=settings.d_model,
            nhead=settings.nhead,
            num_layers=settings.num_layers,
            dim_feedforward=settings.dim_feedforward,
            n_outputs=n_outputs,
            activation=settings.activation,
            vocabulary_size=vocabulary_size,
        )
        # Dropout consumes the same CPU RNG as weight initialization.
        _train_batches(
            net,
            x_tensor,
            y_tensor,
            criterion,
            settings,
            log,
            attention_mask=attention_mask,
            generator=generator,
        )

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
        "n_inputs": n_inputs,
        "n_outputs": n_outputs,
        "classes": classes,
    }
    if vocabulary_size is not None:
        checkpoint["vocabulary_size"] = vocabulary_size
    buf = io.BytesIO()
    torch.save(checkpoint, buf)
    ref = context.emit_artifact(buf.getvalue(), kind="torch.checkpoint")
    log(f"saved Transformer checkpoint as {ref.id}")

    return {"model": Model(net, artifact=ref), "model_file": ref}


def _checkpoint_network(checkpoint: dict[str, Any], model_type: str) -> nn.Module:
    net: nn.Module
    if model_type == "cnn":
        image_channels = checkpoint.get("image_channels")
        cnn = Cnn1dNet if image_channels is None else Cnn2dNet
        net = cnn(
            checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", [])))
            if image_channels is None
            else image_channels,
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
            vocabulary_size=checkpoint.get("vocabulary_size"),
        )
    else:
        net = _build_net(
            n_inputs=checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", []))),
            n_outputs=checkpoint.get("n_outputs", 1),
            hidden_layers=checkpoint.get("hidden_layers", [64, 32]),
            activation=checkpoint.get("activation", "relu"),
        )

    return net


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
        checkpoint = torch.load(io.BytesIO(raw_bytes), weights_only=True)
        if not isinstance(checkpoint, dict) or "state_dict" not in checkpoint:
            raise ValueError("checkpoint is missing its state dictionary")
        model_type = checkpoint.get("model_type", "mlp")
        with _training_rng(0):
            net = _checkpoint_network(checkpoint, model_type)
        net.load_state_dict(checkpoint["state_dict"])
    except Exception as exc:
        raise ValueError("artifact is not a valid deep learning checkpoint") from exc

    net.__dict__["n_features"] = checkpoint.get("n_inputs", len(checkpoint.get("feature_cols", [])))
    _attach_inference_metadata(
        net,
        feature_cols=checkpoint.get("feature_cols", []),
        classes=checkpoint.get("classes", []),
        task=checkpoint.get("task", ""),
    )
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
    if isinstance(net, Cnn2dNet) or (
        isinstance(net, TransformerNet) and net.vocabulary_size is not None
    ):
        raise ValueError("tabular prediction requires a model trained on tabular data")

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
        # Models trained by the training blocks (or restored from their
        # checkpoints) always carry feature metadata. Guessing features by
        # position would silently feed the target column to the model.
        feature_names = getattr(net, "feature_names_in_", None)
        if feature_names is None:
            raise ValueError(
                "model carries no training feature metadata; "
                "predict with a model produced by a training block"
            )
        feature_cols = [str(name) for name in feature_names]
        _require_columns(frame, feature_cols)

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
