"""Data visualization blocks backed by matplotlib.

Each block accepts a :class:`~operad_studio.blocks.values.Dataset`, renders a
chart, and emits the PNG bytes as a plot artifact
(:class:`~operad_studio.artifacts.models.ArtifactRef` with ``kind="plot"``) via
the block context. All six blocks follow the same pattern:

1. Validate config with a Pydantic model.
2. Extract the pandas DataFrame from the ``data`` input.
3. Draw with matplotlib (non-interactive backend).
4. Flush the figure to PNG bytes and store them, closing the figure even when
   drawing fails.
5. Emit the returned :class:`~operad_studio.artifacts.models.ArtifactRef` on the ``plot`` output.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from math import isfinite
from threading import Lock
from typing import Any, Literal, cast

import matplotlib
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from pydantic import BaseModel, Field

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET
from operad_studio.blocks.values import as_dataset

# Set non-interactive backend safely if not already configured.
if matplotlib.get_backend().lower() != "agg":
    matplotlib.use("Agg")

LogSink = Callable[[str], None]

# ---------------------------------------------------------------------------
# Config models
# ---------------------------------------------------------------------------


class ScatterConfig(BaseModel):
    x_col: str = Field(min_length=1, description="Column to plot on the X axis.")
    y_col: str = Field(min_length=1, description="Column to plot on the Y axis.")
    hue_col: str = Field(default="", description="Optional column for colour grouping.")
    title: str = Field(default="", description="Chart title; defaults to 'x vs y'.")


class HistogramConfig(BaseModel):
    column: str = Field(min_length=1, description="Column whose distribution to plot.")
    bins: int = Field(default=20, ge=1, description="Number of histogram bins.")
    title: str = Field(default="", description="Chart title; defaults to column name.")


class BoxConfig(BaseModel):
    column: str = Field(min_length=1, description="Numeric column to summarise.")
    group_by: str = Field(default="", description="Optional categorical column for grouping.")
    title: str = Field(default="", description="Chart title; defaults to column name.")


class BarConfig(BaseModel):
    x_col: str = Field(min_length=1, description="Categorical column for the X axis.")
    y_col: str = Field(min_length=1, description="Numeric column for bar heights.")
    title: str = Field(default="", description="Chart title; defaults to 'y by x'.")


class LineConfig(BaseModel):
    x_col: str = Field(min_length=1, description="Column to plot on the X axis.")
    y_col: str = Field(min_length=1, description="Column to plot on the Y axis.")
    title: str = Field(default="", description="Chart title; defaults to 'y over x'.")


class HeatmapConfig(BaseModel):
    method: Literal["pearson", "spearman", "kendall"] = Field(
        default="pearson",
        description="Correlation method: pearson, spearman, or kendall.",
    )
    title: str = Field(default="", description="Chart title; defaults to 'Correlation matrix'.")


# ---------------------------------------------------------------------------
# Block definitions
# ---------------------------------------------------------------------------

SCATTER = BlockDefinition.from_config_model(
    id="viz.scatter",
    category="Visualization",
    name="Scatter plot",
    version="0.1.0",
    description="Plot two numeric columns as a scatter chart.",
    config_model=ScatterConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

HISTOGRAM = BlockDefinition.from_config_model(
    id="viz.histogram",
    category="Visualization",
    name="Histogram",
    version="0.1.0",
    description="Plot the distribution of one numeric column as a histogram.",
    config_model=HistogramConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

BOX = BlockDefinition.from_config_model(
    id="viz.box",
    category="Visualization",
    name="Box plot",
    version="0.1.0",
    description="Summarise the spread and outliers of a numeric column.",
    config_model=BoxConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

BAR = BlockDefinition.from_config_model(
    id="viz.bar",
    category="Visualization",
    name="Bar chart",
    version="0.1.0",
    description="Plot aggregated bar heights for a categorical column.",
    config_model=BarConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

LINE = BlockDefinition.from_config_model(
    id="viz.line",
    category="Visualization",
    name="Line chart",
    version="0.1.0",
    description="Plot one numeric column against another as a connected line.",
    config_model=LineConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

CORRELATION_HEATMAP = BlockDefinition.from_config_model(
    id="viz.correlation_heatmap",
    category="Visualization",
    name="Correlation heatmap",
    version="0.1.0",
    description="Show pairwise correlations of all numeric columns as a heatmap.",
    config_model=HeatmapConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ARTIFACT_KIND = "plot"
_PLOT_LOCK = Lock()


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    if frame.empty:
        raise ValueError("cannot visualize an empty dataset")
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


@contextmanager
def plot_figure(*args: Any, **kwargs: Any) -> Iterator[tuple[Figure, Axes]]:
    """Create a figure and close it even when drawing raises."""
    # Independent pipeline blocks run in threads. Matplotlib shares renderer state.
    with _PLOT_LOCK:
        fig, ax = plt.subplots(*args, **kwargs)
        try:
            yield fig, cast(Axes, ax)
        finally:
            plt.close(fig)


def emit_plot(context: BlockContext, fig: Figure) -> ArtifactRef:
    """Save the figure as a PNG artifact."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=100)
    return context.emit_artifact(buf.getvalue(), kind=_ARTIFACT_KIND)


# ---------------------------------------------------------------------------
# Runners
# ---------------------------------------------------------------------------


def run_scatter(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Scatter plot of two numeric columns with optional colour grouping."""
    settings = ScatterConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    cols = [settings.x_col, settings.y_col]
    if settings.hue_col:
        cols.append(settings.hue_col)
    _require_columns(frame, cols)

    title = settings.title or f"{settings.x_col} vs {settings.y_col}"

    with plot_figure() as (fig, ax):
        if settings.hue_col:
            # Filter NaN values so empty NaN groups don't create empty legend labels
            valid_hue_series = frame[settings.hue_col].dropna()
            groups = sorted(valid_hue_series.astype(str).unique())
            for group in groups:
                mask = frame[settings.hue_col].astype(str) == group
                ax.scatter(
                    frame.loc[mask, settings.x_col],
                    frame.loc[mask, settings.y_col],
                    label=str(group),
                )
            if groups:
                ax.legend(title=settings.hue_col)
        else:
            ax.scatter(frame[settings.x_col], frame[settings.y_col])

        ax.set_xlabel(settings.x_col)
        ax.set_ylabel(settings.y_col)
        ax.set_title(title)

        plot_ref = emit_plot(context, fig)
    log(f"scatter plot: {title} ({len(frame)} points)")
    return {"plot": plot_ref}


def run_histogram(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Histogram of one column with configurable bin count."""
    settings = HistogramConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_columns(frame, [settings.column])

    title = settings.title or settings.column
    values = frame[settings.column].dropna()
    if values.empty:
        raise ValueError(f"histogram needs at least one non-missing value in {settings.column!r}")
    with plot_figure() as (fig, ax):
        ax.hist(values, bins=settings.bins)
        ax.set_xlabel(settings.column)
        ax.set_ylabel("Count")
        ax.set_title(title)

        plot_ref = emit_plot(context, fig)
    log(f"histogram: {settings.column} ({settings.bins} bins)")
    return {"plot": plot_ref}


def run_box(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Box plot of one numeric column, optionally split by a grouping column."""
    settings = BoxConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    cols = [settings.column]
    if settings.group_by:
        cols.append(settings.group_by)
    _require_columns(frame, cols)

    title = settings.title or settings.column
    with plot_figure() as (fig, ax):
        if settings.group_by:
            # Coerce groups to strings to avoid TypeError on mixed types and sort stably
            valid_rows = frame.dropna(subset=[settings.column, settings.group_by])
            if valid_rows.empty:
                raise ValueError("box plot needs rows with both a value and a group")
            group_strings = valid_rows[settings.group_by].astype(str)
            groups = sorted(group_strings.unique())
            data_per_group = [
                valid_rows.loc[group_strings == g, settings.column].tolist() for g in groups
            ]
            ax.boxplot(data_per_group, tick_labels=groups)
            ax.set_xlabel(settings.group_by)
        else:
            values = frame[settings.column].dropna()
            if values.empty:
                raise ValueError(
                    f"box plot needs at least one non-missing value in {settings.column!r}"
                )
            ax.boxplot(values.tolist(), tick_labels=[settings.column])

        ax.set_ylabel(settings.column)
        ax.set_title(title)

        plot_ref = emit_plot(context, fig)
    log(f"box plot: {settings.column}")
    return {"plot": plot_ref}


def run_bar(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Bar chart: mean of y_col grouped by x_col."""
    settings = BarConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_columns(frame, [settings.x_col, settings.y_col])

    title = settings.title or f"{settings.y_col} by {settings.x_col}"
    grouped = frame.groupby(settings.x_col)[settings.y_col].mean()
    if not isinstance(grouped, pd.Series):
        raise TypeError("expected grouped aggregation to return a Series")
    pairs = [
        (str(k), float(v))
        for k, v in zip(grouped.index.tolist(), grouped.tolist(), strict=True)
        if isfinite(float(v))
    ]
    if not pairs:
        raise ValueError(f"bar chart needs at least one finite value in {settings.y_col!r}")
    x_labels = [label for label, _ in pairs]
    y_heights = [height for _, height in pairs]

    with plot_figure() as (fig, ax):
        ax.bar(x_labels, y_heights)
        ax.set_xlabel(settings.x_col)
        ax.set_ylabel(settings.y_col)
        ax.set_title(title)
        ax.tick_params(axis="x", rotation=45)

        plot_ref = emit_plot(context, fig)
    log(f"bar chart: {title} ({len(x_labels)} bars)")
    return {"plot": plot_ref}


def run_line(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Line chart connecting data points in row order."""
    settings = LineConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_columns(frame, [settings.x_col, settings.y_col])

    title = settings.title or f"{settings.y_col} over {settings.x_col}"
    with plot_figure() as (fig, ax):
        ax.plot(frame[settings.x_col], frame[settings.y_col])
        ax.set_xlabel(settings.x_col)
        ax.set_ylabel(settings.y_col)
        ax.set_title(title)
        ax.tick_params(axis="x", rotation=45)

        plot_ref = emit_plot(context, fig)
    log(f"line chart: {title} ({len(frame)} points)")
    return {"plot": plot_ref}


def run_correlation_heatmap(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Heatmap of pairwise correlations for all numeric columns."""
    settings = HeatmapConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    if frame.empty:
        raise ValueError("cannot visualize an empty dataset")

    numeric = frame.select_dtypes(include="number")
    if numeric.shape[1] < 2:
        raise ValueError("correlation heatmap requires at least two numeric columns")

    corr = numeric.corr(method=settings.method)
    title = settings.title or "Correlation matrix"

    with plot_figure(figsize=(max(4, corr.shape[1]), max(3, corr.shape[0]))) as (fig, ax):
        im = ax.imshow(corr.values, vmin=-1, vmax=1, cmap="coolwarm", aspect="auto")
        fig.colorbar(im, ax=ax)
        ax.set_xticks(range(len(corr.columns)))
        ax.set_yticks(range(len(corr.columns)))
        ax.set_xticklabels(list(corr.columns), rotation=45, ha="right")
        ax.set_yticklabels(list(corr.columns))
        ax.set_title(title)

        for i in range(corr.shape[0]):
            for j in range(corr.shape[1]):
                ax.text(j, i, f"{corr.iloc[i, j]:.2f}", ha="center", va="center", fontsize=8)

        fig.tight_layout()
        plot_ref = emit_plot(context, fig)
    log(f"correlation heatmap: {settings.method} ({corr.shape[1]} columns)")
    return {"plot": plot_ref}


# ---------------------------------------------------------------------------
# Public tuples / dicts consumed by registry.py
# ---------------------------------------------------------------------------

VIZ_BLOCKS: tuple[BlockDefinition, ...] = (
    SCATTER,
    HISTOGRAM,
    BOX,
    BAR,
    LINE,
    CORRELATION_HEATMAP,
)

VIZ_RUNNERS: dict[str, BlockRunnerLike] = {
    "viz.scatter": run_scatter,
    "viz.histogram": run_histogram,
    "viz.box": run_box,
    "viz.bar": run_bar,
    "viz.line": run_line,
    "viz.correlation_heatmap": run_correlation_heatmap,
}
