"""Check the data drawn by diagnostic blocks and their persisted plots."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from sklearn.ensemble import VotingClassifier
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import Dataset, Model, diagnostics
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import ContextualLoggingBlockRunner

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


@pytest.mark.parametrize(
    ("runner", "metric"),
    [
        (diagnostics.run_roc_curve, "AUC"),
        (diagnostics.run_precision_recall_curve, "AP"),
    ],
)
def test_class_curves_use_one_vs_rest_and_skip_absent_labels(
    runner: ContextualLoggingBlockRunner,
    metric: str,
    context: BlockContext,
    plotted_axes: list[Axes],
) -> None:
    x = pd.DataFrame({"signal": [0, 1, 2, 3]})
    estimator = DecisionTreeClassifier(random_state=0).fit(x, ["a", "b", "c", "d"])
    data = Dataset(x.iloc[:3].assign(actual=["a", "b", "c"]))

    runner(
        config={"target": "actual"},
        inputs={"model": Model(estimator), "data": data},
        context=context,
        log=lambda _: None,
    )

    assert plotted_axes[0].get_legend_handles_labels()[1][:3] == [
        f"{label} ({metric} = 1.000)" for label in ("a", "b", "c")
    ]


@pytest.mark.parametrize(
    "runner", [diagnostics.run_roc_curve, diagnostics.run_precision_recall_curve]
)
@pytest.mark.parametrize(("class_count", "with_pipeline"), [(3, False), (4, True)])
def test_class_curves_support_multiclass_svc_ovo_decision_scores(
    runner: ContextualLoggingBlockRunner,
    class_count: int,
    with_pipeline: bool,
    context: BlockContext,
    plotted_axes: list[Axes],
) -> None:
    x = pd.DataFrame({"signal": np.arange(2 * class_count)})
    actual = list("abcd"[:class_count]) * 2
    data = Dataset(x.assign(actual=actual))

    for shape in ("ovr", "ovo"):
        svm = SVC(decision_function_shape=shape)
        estimator = make_pipeline(StandardScaler(), svm) if with_pipeline else svm
        estimator.fit(x, actual)
        runner(
            config={"target": "actual"},
            inputs={"model": Model(estimator), "data": data},
            context=context,
            log=lambda _: None,
        )
        assert svm.decision_function_shape == shape

    expected, converted = plotted_axes
    for expected_line, converted_line in zip(expected.lines, converted.lines, strict=True):
        assert converted_line.get_label() == expected_line.get_label()
        np.testing.assert_allclose(
            np.asarray(converted_line.get_xdata(), dtype=float),
            np.asarray(expected_line.get_xdata(), dtype=float),
        )
        np.testing.assert_allclose(
            np.asarray(converted_line.get_ydata(), dtype=float),
            np.asarray(expected_line.get_ydata(), dtype=float),
        )


@pytest.mark.parametrize(
    ("actual", "message"),
    [
        (["negative"] * 5, "at least two classes"),
        (["unknown"] * 5, "was not trained on"),
    ],
)
def test_class_curves_reject_undefined_label_sets(
    actual: list[str],
    message: str,
    binary_inputs: dict[str, Model | Dataset],
    context: BlockContext,
) -> None:
    data = binary_inputs["data"]
    assert isinstance(data, Dataset)
    inputs = {**binary_inputs, "data": Dataset(data.frame.assign(actual=actual))}
    with pytest.raises(ValueError, match=message):
        diagnostics.run_roc_curve(
            config={"target": "actual"}, inputs=inputs, context=context, log=lambda _: None
        )


def test_roc_supports_svm_decision_scores(context: BlockContext, plotted_axes: list[Axes]) -> None:
    x = pd.DataFrame({"signal": [-2, -1, 1, 2]})
    actual = ["negative", "negative", "positive", "positive"]
    estimator = SVC(kernel="linear").fit(x, actual)

    diagnostics.run_roc_curve(
        config={"target": "actual"},
        inputs={"model": Model(estimator), "data": Dataset(x.assign(actual=actual))},
        context=context,
        log=lambda _: None,
    )

    assert plotted_axes[0].lines[0].get_label() == "positive (AUC = 1.000)"


def test_class_curves_reject_models_without_scores(
    binary_inputs: dict[str, Model | Dataset], context: BlockContext
) -> None:
    x = pd.DataFrame({"signal": [0, 1, 2, 3]})
    classifier = VotingClassifier(estimators=[("tree", DecisionTreeClassifier())])
    classifier.fit(x, ["negative", "negative", "positive", "positive"])

    with pytest.raises(ValueError, match="require predict_proba or decision_function"):
        diagnostics.run_precision_recall_curve(
            config={"target": "actual"},
            inputs={**binary_inputs, "model": Model(classifier)},
            context=context,
            log=lambda _: None,
        )


def test_confusion_matrix_rows_are_actual_and_columns_are_predicted(
    binary_inputs: dict[str, Model | Dataset], context: BlockContext, plotted_axes: list[Axes]
) -> None:
    diagnostics.run_confusion_matrix(
        config={"target": "actual"}, inputs=binary_inputs, context=context, log=lambda _: None
    )

    ax = plotted_axes[0]
    np.testing.assert_array_equal(ax.images[0].get_array(), [[2, 1], [0, 2]])
    assert [label.get_text() for label in ax.get_yticklabels()] == ["negative", "positive"]
    assert [label.get_text() for label in ax.get_xticklabels()] == ["negative", "positive"]
    assert ax.get_ylabel() == "True label"
    assert ax.get_xlabel() == "Predicted label"


def test_residual_plot_uses_prediction_and_actual_minus_prediction(
    context: BlockContext, plotted_axes: list[Axes]
) -> None:
    x = pd.DataFrame({"signal": [0, 1, 2]})
    estimator = LinearRegression().fit(x, [1, 3, 5])
    diagnostics.run_residual_plot(
        config={"target": "actual"},
        inputs={"model": Model(estimator), "data": Dataset(x.assign(actual=[0, 3, 7]))},
        context=context,
        log=lambda _: None,
    )

    ax = plotted_axes[0]
    np.testing.assert_allclose(
        np.asarray(ax.collections[0].get_offsets(), dtype=float),
        [[1, -1], [3, 0], [5, 2]],
        atol=1e-12,
    )
    np.testing.assert_array_equal(ax.lines[0].get_ydata(), [0, 0])


def test_residual_plot_rejects_non_finite_targets(context: BlockContext) -> None:
    x = pd.DataFrame({"signal": [0, 1]})
    estimator = LinearRegression().fit(x, [1, 2])

    with pytest.raises(ValueError, match="require finite target"):
        diagnostics.run_residual_plot(
            config={"target": "actual"},
            inputs={"model": Model(estimator), "data": Dataset(x.assign(actual=[1, np.inf]))},
            context=context,
            log=lambda _: None,
        )


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ({"target": "missing"}, "target column 'missing' not found"),
        ({"target": "actual", "features": ["missing"]}, "missing feature columns"),
        ({"target": "actual", "features": ["signal", "signal"]}, "duplicate column names"),
    ],
)
def test_diagnostic_rejects_invalid_target_or_features(
    config: dict[str, object],
    message: str,
    binary_inputs: dict[str, Model | Dataset],
    context: BlockContext,
) -> None:
    with pytest.raises(ValueError, match=message):
        diagnostics.run_confusion_matrix(
            config=config, inputs=binary_inputs, context=context, log=lambda _: None
        )


@pytest.mark.parametrize(
    ("frame", "message"),
    [
        (pd.DataFrame(columns=["signal", "actual"]), "empty dataset"),
        (pd.DataFrame({"signal": [0], "actual": [None]}), "contains missing values"),
        (
            pd.DataFrame([[0, 1, "negative"]], columns=["signal", "signal", "actual"]),
            "unique dataset",
        ),
    ],
)
def test_diagnostic_rejects_invalid_evaluation_data(
    frame: pd.DataFrame,
    message: str,
    binary_inputs: dict[str, Model | Dataset],
    context: BlockContext,
) -> None:
    with pytest.raises(ValueError, match=message):
        diagnostics.run_confusion_matrix(
            config={"target": "actual"},
            inputs={**binary_inputs, "data": Dataset(frame)},
            context=context,
            log=lambda _: None,
        )


def test_regression_diagnostic_rejects_a_classifier(
    binary_inputs: dict[str, Model | Dataset], context: BlockContext
) -> None:
    with pytest.raises(TypeError, match="require a fitted regressor"):
        diagnostics.run_residual_plot(
            config={"target": "actual"}, inputs=binary_inputs, context=context, log=lambda _: None
        )


def test_feature_importance_ranks_tree_features_and_honors_top_n(
    context: BlockContext, plotted_axes: list[Axes]
) -> None:
    x = pd.DataFrame({"constant": [1, 1, 1, 1], "signal": [0, 1, 2, 3]})
    model = DecisionTreeClassifier(random_state=0).fit(x, [0, 0, 1, 1])
    diagnostics.run_feature_importance(
        config={"top_n": 1}, inputs={"model": Model(model)}, context=context, log=lambda _: None
    )

    ax = plotted_axes[0]
    assert [label.get_text() for label in ax.get_yticklabels()] == ["signal"]
    bar = ax.patches[0]
    assert isinstance(bar, Rectangle)
    assert bar.get_width() == pytest.approx(1)


def test_feature_importance_uses_mean_absolute_coefficients_and_positional_names(
    context: BlockContext, plotted_axes: list[Axes]
) -> None:
    x = np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
    targets = x @ np.array([[-5, 1], [1, 3]])
    model = LinearRegression().fit(x, targets)
    diagnostics.run_feature_importance(
        config={}, inputs={"model": Model(model)}, context=context, log=lambda _: None
    )

    ax = plotted_axes[0]
    assert [label.get_text() for label in ax.get_yticklabels()] == ["Feature 1", "Feature 2"]
    assert ax.yaxis_inverted()
    assert ax.get_xlabel() == "Mean absolute coefficient"
    bars = [bar for bar in ax.patches if isinstance(bar, Rectangle)]
    np.testing.assert_allclose([bar.get_width() for bar in bars], [3, 2])


def test_feature_importance_rejects_models_without_importances_or_coefficients(
    context: BlockContext,
) -> None:
    with pytest.raises(ValueError, match="feature_importances_ or coef_"):
        diagnostics.run_feature_importance(
            config={}, inputs={"model": Model(object())}, context=context, log=lambda _: None
        )


@pytest.mark.parametrize("expand_features", [False, True])
def test_feature_importance_supports_pipeline_models(
    context: BlockContext, plotted_axes: list[Axes], expand_features: bool
) -> None:
    x = pd.DataFrame({"a": [0.0, 1.0, 2.0, 3.0], "b": [0.0, 1.0, 0.0, 1.0]})
    preprocess = PolynomialFeatures(include_bias=False) if expand_features else StandardScaler()
    pipeline = make_pipeline(preprocess, LinearRegression()).fit(x, [0.0, 1.0, 2.0, 3.0])

    diagnostics.run_feature_importance(
        config={}, inputs={"model": Model(pipeline)}, context=context, log=lambda _: None
    )

    ax = plotted_axes[0]
    assert {label.get_text() for label in ax.get_yticklabels()} == (
        {"a", "b", "a^2", "a b", "b^2"} if expand_features else {"a", "b"}
    )
    assert ax.get_xlabel() == "Absolute coefficient"
