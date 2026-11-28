"""Check the data drawn by diagnostic blocks and their persisted plots."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from sklearn.tree import DecisionTreeClassifier

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import Dataset, Model, diagnostics
from operad_studio.blocks.context import BlockContext

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(tmp_path / "artifacts")


@pytest.fixture
def context(store: ArtifactStore) -> BlockContext:
    return BlockContext(run_id="run-1", block_id="diagnostic-1", artifacts=store)


@pytest.fixture
def plotted_axes(monkeypatch: pytest.MonkeyPatch) -> list[Axes]:
    axes: list[Axes] = []
    emit_plot = diagnostics.emit_plot

    def capture(context: BlockContext, figure: Figure) -> ArtifactRef:
        axes.append(figure.axes[0])
        return emit_plot(context, figure)

    monkeypatch.setattr(diagnostics, "emit_plot", capture)
    return axes


@pytest.fixture
def binary_inputs() -> dict[str, Model | Dataset]:
    estimator = DecisionTreeClassifier(random_state=0).fit(
        pd.DataFrame({"signal": [0, 1, 2, 3]}),
        ["negative", "negative", "positive", "positive"],
    )
    data = Dataset(
        pd.DataFrame(
            {
                "unused": [99] * 5,
                "actual": ["negative", "negative", "positive", "negative", "positive"],
                "signal": [0, 1, 2, 3, 3],
            }
        )
    )
    return {"model": Model(estimator), "data": data}


def test_roc_uses_positive_class_scores_and_emits_png(
    binary_inputs: dict[str, Model | Dataset],
    context: BlockContext,
    store: ArtifactStore,
    plotted_axes: list[Axes],
) -> None:
    result = diagnostics.run_roc_curve(
        config={"target": "actual", "title": "Holdout ROC"},
        inputs=binary_inputs,
        context=context,
        log=lambda _: None,
    )

    ref = result["plot"]
    assert isinstance(ref, ArtifactRef)
    assert store.get_metadata(ref).kind == "plot"
    assert store.read(ref).startswith(_PNG_SIGNATURE)
    ax = plotted_axes[0]
    assert ax.get_title() == "Holdout ROC"
    curve = ax.lines[0]
    assert curve.get_label() == "positive (AUC = 0.833)"
    np.testing.assert_allclose(np.asarray(curve.get_xdata(), dtype=float), [0, 1 / 3, 1])
    np.testing.assert_allclose(np.asarray(curve.get_ydata(), dtype=float), [0, 1, 1])


def test_precision_recall_uses_average_precision(
    binary_inputs: dict[str, Model | Dataset], context: BlockContext, plotted_axes: list[Axes]
) -> None:
    diagnostics.run_precision_recall_curve(
        config={"target": "actual", "features": ["signal"]},
        inputs=binary_inputs,
        context=context,
        log=lambda _: None,
    )

    curve = plotted_axes[0].lines[0]
    assert curve.get_label() == "positive (AP = 0.667)"
    assert curve.get_drawstyle() == "steps-post"
    np.testing.assert_allclose(np.asarray(curve.get_xdata(), dtype=float), [1, 1, 0])
    np.testing.assert_allclose(np.asarray(curve.get_ydata(), dtype=float), [2 / 5, 2 / 3, 1])
