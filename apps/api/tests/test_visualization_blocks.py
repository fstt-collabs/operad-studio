"""Tests for the data visualization blocks in operad_studio.blocks.visualization."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import builtin_registry, builtin_runner_registry
from operad_studio.blocks.types import ARTIFACT, DATASET
from operad_studio.blocks.values import Dataset
from operad_studio.blocks.visualization import (
    VIZ_BLOCKS,
    VIZ_RUNNERS,
    run_bar,
    run_box,
    run_correlation_heatmap,
    run_histogram,
    run_line,
    run_scatter,
)
from operad_studio.pipelines import PipelineManager

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(root=tmp_path / "artifacts")


@pytest.fixture
def context(store: ArtifactStore) -> BlockContext:
    return BlockContext(run_id="run-1", block_id="viz-1", artifacts=store)


@pytest.fixture
def sample_dataset() -> Dataset:
    return Dataset(
        pd.DataFrame(
            {
                "x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
                "y": [2.0, 4.1, 5.9, 8.2, 9.8, 12.1],
                "z": [6.0, 5.0, 4.0, 3.0, 2.0, 1.0],
                "group": ["a", "a", "b", "b", "c", "c"],
            }
        )
    )


def _assert_valid_plot_artifact(result: object, store: ArtifactStore) -> ArtifactRef:
    assert isinstance(result, dict)
    assert "plot" in result
    ref = result["plot"]
    assert isinstance(ref, ArtifactRef)
    metadata = store.get_metadata(ref)
    assert metadata.kind == "plot"
    assert metadata.size > 100
    raw = store.read(ref)
    assert raw.startswith(_PNG_SIGNATURE)
    assert len(raw) == metadata.size
    return ref


def test_viz_block_definitions_and_registry() -> None:
    expected_ids = {
        "viz.scatter",
        "viz.histogram",
        "viz.box",
        "viz.bar",
        "viz.line",
        "viz.correlation_heatmap",
    }
    assert {b.id for b in VIZ_BLOCKS} == expected_ids
    assert set(VIZ_RUNNERS) == expected_ids

    registry = builtin_registry()
    runner_registry = builtin_runner_registry()
    for block_id in expected_ids:
        defn = registry.get(block_id)
        assert [p.name for p in defn.inputs] == ["data"]
        assert defn.inputs[0].data_type == DATASET
        assert [p.name for p in defn.outputs] == ["plot"]
        assert defn.outputs[0].data_type == ARTIFACT
        assert block_id in runner_registry
        assert runner_registry.accepts_context(block_id)
        assert runner_registry.accepts_log(block_id)


def test_scatter_basic_and_hue_with_nan(
    sample_dataset: Dataset, context: BlockContext, store: ArtifactStore
) -> None:
    logs: list[str] = []
    res = run_scatter(
        config={"x_col": "x", "y_col": "y"},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res, store)
    assert logs and "scatter plot" in logs[0]

    # Include NaN in hue column to verify robust legend handling
    frame_with_nan = sample_dataset.frame.copy()
    frame_with_nan.loc[0, "group"] = None
    res_hue = run_scatter(
        config={"x_col": "x", "y_col": "y", "hue_col": "group", "title": "Grouped"},
        inputs={"data": Dataset(frame_with_nan)},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res_hue, store)


def test_histogram(sample_dataset: Dataset, context: BlockContext, store: ArtifactStore) -> None:
    logs: list[str] = []
    res = run_histogram(
        config={"column": "x", "bins": 3, "title": "X dist"},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res, store)
    assert logs and "histogram" in logs[0]


def test_box_single_and_grouped_mixed_types(
    sample_dataset: Dataset, context: BlockContext, store: ArtifactStore
) -> None:
    logs: list[str] = []
    res_single = run_box(
        config={"column": "y"},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res_single, store)

    # Mixed-type group values and some NaNs
    mixed_frame = sample_dataset.frame.copy()
    mixed_frame["mixed_group"] = [1, "two", 3, "four", None, 6]
    res_grouped = run_box(
        config={"column": "y", "group_by": "mixed_group", "title": "Y by mixed"},
        inputs={"data": Dataset(mixed_frame)},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res_grouped, store)


def test_bar(sample_dataset: Dataset, context: BlockContext, store: ArtifactStore) -> None:
    logs: list[str] = []
    res = run_bar(
        config={"x_col": "group", "y_col": "y"},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res, store)
    assert logs and "bar chart" in logs[0]


def test_line(sample_dataset: Dataset, context: BlockContext, store: ArtifactStore) -> None:
    logs: list[str] = []
    res = run_line(
        config={"x_col": "x", "y_col": "y", "title": "Trend"},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res, store)
    assert logs and "line chart" in logs[0]


@pytest.mark.parametrize("method", ["pearson", "spearman", "kendall"])
def test_correlation_heatmap(
    method: str, sample_dataset: Dataset, context: BlockContext, store: ArtifactStore
) -> None:
    logs: list[str] = []
    res = run_correlation_heatmap(
        config={"method": method},
        inputs={"data": sample_dataset},
        context=context,
        log=logs.append,
    )
    _assert_valid_plot_artifact(res, store)
    assert logs and method in logs[0]


def test_missing_column_raises(sample_dataset: Dataset, context: BlockContext) -> None:
    with pytest.raises(ValueError, match="missing columns"):
        run_scatter(
            config={"x_col": "x", "y_col": "nonexistent"},
            inputs={"data": sample_dataset},
            context=context,
            log=lambda _: None,
        )


def test_correlation_heatmap_requires_two_numeric_columns(
    context: BlockContext,
) -> None:
    one_num = Dataset(pd.DataFrame({"x": [1.0, 2.0], "cat": ["a", "b"]}))
    with pytest.raises(ValueError, match="at least two numeric columns"):
        run_correlation_heatmap(
            config={},
            inputs={"data": one_num},
            context=context,
            log=lambda _: None,
        )


def test_visualization_rejects_empty_dataset(context: BlockContext) -> None:
    empty = Dataset(pd.DataFrame({"x": [], "y": []}))
    with pytest.raises(ValueError, match="empty dataset"):
        run_scatter(
            config={"x_col": "x", "y_col": "y"},
            inputs={"data": empty},
            context=context,
            log=lambda _: None,
        )
    with pytest.raises(ValueError, match="empty dataset"):
        run_histogram(
            config={"column": "x"},
            inputs={"data": empty},
            context=context,
            log=lambda _: None,
        )
    with pytest.raises(ValueError, match="empty dataset"):
        run_correlation_heatmap(
            config={},
            inputs={"data": empty},
            context=context,
            log=lambda _: None,
        )


def test_box_without_valid_grouped_rows_closes_figure(context: BlockContext) -> None:
    no_values = Dataset(pd.DataFrame({"y": [None, None], "g": ["a", "b"]}))
    before = len(plt.get_fignums())
    with pytest.raises(ValueError, match="rows with both a value and a group"):
        run_box(
            config={"column": "y", "group_by": "g"},
            inputs={"data": no_values},
            context=context,
            log=lambda _: None,
        )
    assert len(plt.get_fignums()) == before


def test_visualization_pipeline_wiring() -> None:
    manager = PipelineManager(builtin_registry())
    pipeline = manager.parse(
        {
            "name": "viz_pipeline",
            "blocks": [
                {
                    "id": "src",
                    "block": "data.load_csv",
                    "config": {"file_id": "source-file"},
                },
                {
                    "id": "scatter_plot",
                    "block": "viz.scatter",
                    "config": {"x_col": "x", "y_col": "y"},
                },
                {
                    "id": "export_plot",
                    "block": "export.file",
                    "config": {"name": "scatter.png"},
                },
            ],
            "links": [
                {
                    "source": {"block": "src", "port": "data"},
                    "target": {"block": "scatter_plot", "port": "data"},
                },
                {
                    "source": {"block": "scatter_plot", "port": "plot"},
                    "target": {"block": "export_plot", "port": "artifact"},
                },
            ],
        }
    )
    assert len(pipeline.steps) == 3
    assert [step.id for step in pipeline.steps] == [
        "src",
        "scatter_plot",
        "export_plot",
    ]


def test_histogram_box_and_bar_reject_all_missing_values(context: BlockContext) -> None:
    missing = Dataset(pd.DataFrame({"x": [float("nan"), float("nan")]}))
    with pytest.raises(ValueError, match="non-missing"):
        run_histogram(
            config={"column": "x"}, inputs={"data": missing}, context=context, log=lambda _: None
        )
    with pytest.raises(ValueError, match="non-missing"):
        run_box(
            config={"column": "x"}, inputs={"data": missing}, context=context, log=lambda _: None
        )

    grouped_missing = Dataset(pd.DataFrame({"g": ["a", "b"], "x": [float("nan"), float("nan")]}))
    with pytest.raises(ValueError, match="finite"):
        run_bar(
            config={"x_col": "g", "y_col": "x"},
            inputs={"data": grouped_missing},
            context=context,
            log=lambda _: None,
        )
