"""Values that cross block boundaries.

A :class:`~operad_studio.blocks.types.DataType` names a kind; this module fixes
the Python value used for each kind by the shipped blocks. A ``dataset`` port
carries a :class:`Dataset` wrapping a pandas DataFrame, a ``tensor_dataset``
port carries a :class:`TensorDataset`, a ``model`` port carries a fitted
:class:`Model`, and an ``artifact`` port carries an
:class:`~operad_studio.artifacts.models.ArtifactRef`. Evaluation ports carry
:class:`Metrics`; plots and charts are emitted as ordinary artifacts with
``kind="plot"``. One representation per kind means producers and consumers compose
without an adapter in between. Mock runners may still pass arbitrary values,
but real blocks reject anything that is not the documented type.

Each payload describes itself through ``as_record()``, the hook the executor
uses to write compact summaries to run records. The live objects are what flow
to downstream runners.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import pandas as pd

from operad_studio.artifacts.models import ArtifactRef

if TYPE_CHECKING:
    from torch import Tensor


@dataclass(frozen=True, slots=True)
class Dataset:
    """A tabular value: one pandas DataFrame, passed by reference.

    The wrapper gives dataset ports a stable nominal type; the frame itself is
    what transforms and models operate on. Blocks that change it must copy
    first so an upstream value is never mutated in place.
    """

    frame: pd.DataFrame

    def as_record(self) -> dict[str, Any]:
        """A short description for the run record, not the rows themselves."""
        return {
            "kind": "dataset",
            "rows": len(self.frame),
            "columns": [str(column) for column in self.frame.columns],
        }


@dataclass(frozen=True, slots=True)
class TensorDataset:
    """Batched PyTorch features with optional row-aligned labels and attention mask.

    Text batches carry the vocabulary size including reserved token IDs.
    """

    features: Tensor
    labels: tuple[str | int | float | bool, ...] | None = None
    attention_mask: Tensor | None = None
    vocabulary_size: int | None = None

    def __post_init__(self) -> None:
        if self.features.ndim == 0:
            raise ValueError("tensor dataset features require a sample axis")
        if self.labels is not None and len(self.labels) != len(self.features):
            raise ValueError("tensor dataset labels must align with feature rows")
        if self.attention_mask is not None and self.attention_mask.shape != self.features.shape:
            raise ValueError("attention mask must have the same shape as the features")

    def as_record(self) -> dict[str, Any]:
        """Summarize tensors and label presence for the run record."""
        record = {
            "kind": "tensor_dataset",
            "rows": len(self.features),
            "features": {
                "shape": list(self.features.shape),
                "dtype": str(self.features.dtype),
            },
            "labeled": self.labels is not None,
        }
        if self.attention_mask is not None:
            record["attention_mask"] = {
                "shape": list(self.attention_mask.shape),
                "dtype": str(self.attention_mask.dtype),
            }
        if self.vocabulary_size is not None:
            record["vocabulary_size"] = self.vocabulary_size
        return record


@dataclass(frozen=True, slots=True)
class Model:
    """A fitted estimator, with the artifact it was persisted as."""

    estimator: Any
    artifact: ArtifactRef | None = None

    def as_record(self) -> dict[str, Any]:
        """Summarize the estimator without trying to serialize its parameters."""
        return {
            "kind": "model",
            "estimator": type(self.estimator).__name__,
            "artifact": self.artifact.model_dump(mode="json") if self.artifact else None,
        }


@dataclass(frozen=True, slots=True)
class Metrics:
    """Named evaluation scores, with ``None`` for scores that are undefined."""

    values: dict[str, float | None]

    def __post_init__(self) -> None:
        if not self.values or any(not name for name in self.values):
            raise ValueError("metrics require at least one non-empty score name")
        if any(value is not None and not math.isfinite(value) for value in self.values.values()):
            raise ValueError("metric scores must be finite numbers or None")

    def as_record(self) -> dict[str, Any]:
        """Return scores in the run record using their stable metric names."""
        return {"kind": "metrics", "values": dict(self.values)}


def as_dataset(value: Any) -> Dataset:
    """Return a dataset value, rejecting the loose dicts mocks may pass."""
    if isinstance(value, Dataset):
        return value
    raise TypeError(f"expected a Dataset for a dataset port, got {type(value).__name__}")


def as_model(value: Any) -> Model:
    """Return a model value from a model port."""
    if isinstance(value, Model):
        return value
    raise TypeError(f"expected a Model for the model port, got {type(value).__name__}")


def as_artifact(value: Any) -> ArtifactRef:
    """Return an artifact value, rejecting anything but a stored reference."""
    if isinstance(value, ArtifactRef):
        return value
    raise TypeError(f"expected an ArtifactRef for an artifact port, got {type(value).__name__}")


def as_metrics(value: Any) -> Metrics:
    """Return a metrics value, rejecting arbitrary mappings from mock runners."""
    if isinstance(value, Metrics):
        return value
    raise TypeError(f"expected Metrics, got {type(value).__name__}")
