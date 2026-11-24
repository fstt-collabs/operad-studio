"""Tests for the metric and chart value contracts."""

from __future__ import annotations

import math

import pytest

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks import (
    ANY,
    CHART,
    DATASET,
    METRICS,
    Chart,
    DataType,
    Metrics,
    as_artifact,
    as_chart,
    as_metrics,
    is_compatible,
)


def test_metric_and_chart_kinds_are_zero_arity() -> None:
    assert str(METRICS) == "metrics"
    assert str(CHART) == "chart"
    assert METRICS.parameters == ()
    assert CHART.parameters == ()
    assert DataType(kind=METRICS.kind) == METRICS
    assert DataType(kind=CHART.kind) == CHART


def test_metric_and_chart_compatibility() -> None:
    assert is_compatible(METRICS, METRICS)
    assert is_compatible(CHART, CHART)
    assert is_compatible(ANY, METRICS)
    assert is_compatible(CHART, ANY)
    assert not is_compatible(METRICS, CHART)
    assert not is_compatible(DATASET, METRICS)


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


def test_chart_validation() -> None:
    artifact = ArtifactRef(id="0" * 32)

    with pytest.raises(ValueError, match="media_type must not be empty"):
        Chart(artifact, "")
    with pytest.raises(ValueError, match="media_type must not be empty"):
        Chart(artifact, "   ")

    assert Chart(artifact, "image/png").media_type == "image/png"


def test_chart_as_record() -> None:
    artifact = ArtifactRef(id="0" * 32)
    chart = Chart(artifact, "image/png")

    assert chart.as_record() == {
        "kind": "chart",
        "artifact": {"id": "0" * 32},
        "media_type": "image/png",
    }


def test_value_helpers_accept_only_documented_types() -> None:
    artifact = ArtifactRef(id="0" * 32)
    scores = Metrics({"accuracy": 0.5})
    chart = Chart(artifact, "image/png")

    assert as_metrics(scores) is scores
    assert as_chart(chart) is chart
    assert as_artifact(artifact) is artifact

    with pytest.raises(TypeError, match="expected Metrics"):
        as_metrics({"accuracy": 0.5})
    with pytest.raises(TypeError, match="expected Chart"):
        as_chart(artifact)
