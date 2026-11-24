"""Tests for the metrics value contract."""

from __future__ import annotations

import math

import pytest

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks import (
    ANY,
    ARTIFACT,
    DATASET,
    METRICS,
    DataType,
    Metrics,
    as_artifact,
    as_metrics,
    is_compatible,
)


def test_metrics_kind_is_zero_arity() -> None:
    assert str(METRICS) == "metrics"
    assert METRICS.parameters == ()
    assert DataType(kind=METRICS.kind) == METRICS


def test_metrics_compatibility() -> None:
    assert is_compatible(METRICS, METRICS)
    assert is_compatible(ANY, METRICS)
    assert is_compatible(METRICS, ANY)
    assert not is_compatible(DATASET, METRICS)


def test_plots_remain_artifacts() -> None:
    artifact = ArtifactRef(id="0" * 32)
    assert as_artifact(artifact) is artifact
    assert is_compatible(ARTIFACT, ARTIFACT)
    assert not is_compatible(METRICS, ARTIFACT)


def test_metrics_validation() -> None:
    with pytest.raises(ValueError, match="at least one non-empty score name"):
        Metrics({})
    with pytest.raises(ValueError, match="at least one non-empty score name"):
        Metrics({"": 1.0})
    with pytest.raises(ValueError, match="finite numbers or None"):
        Metrics({"loss": math.nan})
    with pytest.raises(ValueError, match="finite numbers or None"):
        Metrics({"loss": math.inf})

    scores = Metrics({"accuracy": 0.5, "f1": None})
    assert scores.values == {"accuracy": 0.5, "f1": None}


def test_metrics_as_record() -> None:
    scores = Metrics({"accuracy": 0.5, "f1": None})
    record = scores.as_record()

    assert record == {"kind": "metrics", "values": {"accuracy": 0.5, "f1": None}}
    record["values"]["accuracy"] = 0.0
    assert scores.values["accuracy"] == 0.5


def test_as_metrics_accepts_only_metrics() -> None:
    scores = Metrics({"accuracy": 0.5})
    assert as_metrics(scores) is scores
    with pytest.raises(TypeError, match="expected Metrics"):
        as_metrics({"accuracy": 0.5})
