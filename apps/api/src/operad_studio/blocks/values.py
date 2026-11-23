"""Values that cross block boundaries.

A :class:`~operad_studio.blocks.types.DataType` names a kind; this module fixes
the Python value used for each kind by the shipped blocks. A ``dataset`` port
carries a :class:`Dataset` wrapping a pandas DataFrame, a ``model`` port carries
a fitted :class:`Model`, and an ``artifact`` port carries an
:class:`~operad_studio.artifacts.models.ArtifactRef`. One representation per
kind means producers and consumers compose without an adapter in between, which
is the choice recorded for #35. Mock runners may still pass arbitrary values,
but real blocks reject anything that is not the documented type.

Both payloads describe themselves through ``as_record()``, the hook the
[executor](../execution.md) already uses to write compact summaries to run
records. The live objects are what flow to downstream runners.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from operad_studio.artifacts.models import ArtifactRef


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
class Model:
    """A fitted estimator, with the artifact and metrics produced alongside it."""

    estimator: Any
    artifact: ArtifactRef | None = None
    metrics: dict[str, float] = field(default_factory=dict)

    def as_record(self) -> dict[str, Any]:
        """Summarize the estimator without trying to serialize its parameters."""
        return {
            "kind": "model",
            "estimator": type(self.estimator).__name__,
            "artifact": self.artifact.model_dump(mode="json") if self.artifact else None,
            "metrics": dict(self.metrics),
        }


def as_dataset(value: Any) -> Dataset:
    """Return a dataset value, rejecting the loose dicts mocks may pass."""
    if isinstance(value, Dataset):
        return value
    raise TypeError(f"expected a Dataset for a dataset port, got {type(value).__name__}")


def as_model(value: Any) -> Model:
    """Return a model value, rejecting anything else."""
    if isinstance(value, Model):
        return value
    raise TypeError(f"expected a Model for a model port, got {type(value).__name__}")


def as_artifact(value: Any) -> ArtifactRef:
    """Return an artifact value, rejecting anything but a stored reference."""
    if isinstance(value, ArtifactRef):
        return value
    raise TypeError(f"expected an ArtifactRef for an artifact port, got {type(value).__name__}")
