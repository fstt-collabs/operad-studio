"""Model diagnostics that emit PNG plot artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import suppress
from copy import copy
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from pydantic import BaseModel, Field
from scipy.sparse import issparse
from sklearn.base import is_classifier, is_regressor
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    auc,
    average_precision_score,
    precision_recall_curve,
    roc_curve,
)
from sklearn.pipeline import Pipeline
from sklearn.svm import SVC, NuSVC

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.evaluation import split_xy
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import as_dataset, as_model
from operad_studio.blocks.visualization import LogSink, emit_plot, plot_figure

_MODEL_INPUTS = (Port(name="model", data_type=MODEL),)
_DATA_INPUTS = (*_MODEL_INPUTS, Port(name="data", data_type=DATASET))
_PLOT_OUTPUTS = (Port(name="plot", data_type=ARTIFACT),)


class _PlotConfig(BaseModel):
    title: str = Field(default="", description="Optional chart title.")


class TargetPlotConfig(_PlotConfig):
    target: str = Field(min_length=1, description="Column with the true values.")
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns in training order. By default use the model's fitted feature "
            "names if available, otherwise use all columns except the target."
        ),
    )


ROC_CURVE = BlockDefinition.from_config_model(
    id="viz.roc_curve",
    category="Visualization",
    name="ROC curve",
    version="0.1.0",
    description="Plot true positive rate against false positive rate for a fitted classifier.",
    config_model=TargetPlotConfig,
    inputs=_DATA_INPUTS,
    outputs=_PLOT_OUTPUTS,
)


def _prediction_inputs(
    inputs: Mapping[str, Any], settings: TargetPlotConfig
) -> tuple[Any, pd.DataFrame, pd.Series]:
    estimator = as_model(inputs["model"]).estimator
    frame = as_dataset(inputs["data"]).frame
    if not frame.columns.is_unique:
        raise ValueError("diagnostics require unique dataset column names")

    fitted_names = getattr(estimator, "feature_names_in_", None)
    features = settings.features
    if not features and fitted_names is not None:
        features = list(fitted_names)

    x, actual = split_xy(frame, settings.target, features)
    if actual.isna().any():
        raise ValueError(f"target column {settings.target!r} contains missing values")
    return estimator, x, actual


def _class_labels(estimator: Any, actual: pd.Series) -> NDArray[Any]:
    if not is_classifier(estimator):
        raise TypeError("classification diagnostics require a fitted classifier")
    labels = np.asarray(getattr(estimator, "classes_", []))
    if labels.ndim != 1 or not labels.size:
        raise ValueError("classification diagnostics require fitted single-output class labels")
    if not actual.isin(labels).all():
        raise ValueError("target values contain labels the classifier was not trained on")
    return labels


def _classwise_decision_estimator(estimator: Any) -> Any:
    """Use the fitted SVM's classwise scores without changing the shared model."""
    if isinstance(estimator, (SVC, NuSVC)) and estimator.decision_function_shape == "ovo":
        # Use scikit-learn's conversion of pairwise margins to one score per class.
        return copy(estimator).set_params(decision_function_shape="ovr")
    if isinstance(estimator, Pipeline) and estimator.steps:
        name, final = estimator.steps[-1]
        classwise = _classwise_decision_estimator(final)
        if classwise is not final:
            pipeline = copy(estimator)
            pipeline.steps = [*estimator.steps[:-1], (name, classwise)]
            return pipeline
    return estimator


def _class_scores(estimator: Any, x: pd.DataFrame, labels: NDArray[Any]) -> NDArray[np.float64]:
    predict_proba = getattr(estimator, "predict_proba", None)
    decision_function = getattr(estimator, "decision_function", None)
    if callable(predict_proba):
        scores = np.asarray(predict_proba(x), dtype=float)
    elif callable(decision_function):
        if len(labels) > 2:
            decision_function = _classwise_decision_estimator(estimator).decision_function
        scores = np.asarray(decision_function(x), dtype=float)
        if len(labels) == 2 and scores.ndim == 1:
            # A binary decision function ranks the second fitted class.
            scores = np.column_stack((-scores, scores))
    else:
        raise ValueError("classification curves require predict_proba or decision_function")

    if scores.shape != (len(x), len(labels)) or not np.isfinite(scores).all():
        raise ValueError("classifier must return one finite score per sample and class")
    return scores


def _curve_inputs(
    inputs: Mapping[str, Any], settings: TargetPlotConfig
) -> list[tuple[str, NDArray[np.bool_], NDArray[np.float64]]]:
    estimator, x, actual = _prediction_inputs(inputs, settings)
    labels = _class_labels(estimator, actual)
    if actual.nunique() < 2:
        raise ValueError("classification curves require at least two classes in the dataset")

    scores = _class_scores(estimator, x, labels)
    # Use the conventional positive class for binary tasks and one-vs-rest for multiclass.
    first = 1 if len(labels) == 2 else 0
    return [
        (str(label), np.asarray(actual == label, dtype=bool), scores[:, index])
        for index, label in enumerate(labels)
        if index >= first and (actual == label).any()
    ]


def run_roc_curve(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    settings = TargetPlotConfig.model_validate(config)
    curves = _curve_inputs(inputs, settings)
    with plot_figure() as (fig, ax):
        for label, actual, scores in curves:
            fpr, tpr, _ = roc_curve(actual, scores)
            ax.plot(fpr, tpr, label=f"{label} (AUC = {auc(fpr, tpr):.3f})")
        ax.plot([0, 1], [0, 1], linestyle="--", color="gray", label="Chance")
        ax.set(
            xlabel="False positive rate",
            ylabel="True positive rate",
            title=settings.title or "ROC curve",
            xlim=(0, 1),
            ylim=(0, 1.05),
        )
        ax.legend(loc="lower right")
        plot = emit_plot(context, fig)
    log(f"ROC curve: {len(curves)} class curve(s)")
    return {"plot": plot}


PRECISION_RECALL_CURVE = BlockDefinition.from_config_model(
    id="viz.precision_recall_curve",
    category="Visualization",
    name="Precision-recall curve",
    version="0.1.0",
    description="Plot precision against recall for a fitted classifier.",
    config_model=TargetPlotConfig,
    inputs=_DATA_INPUTS,
    outputs=_PLOT_OUTPUTS,
)


def run_precision_recall_curve(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    settings = TargetPlotConfig.model_validate(config)
    curves = _curve_inputs(inputs, settings)
    with plot_figure() as (fig, ax):
        for label, actual, scores in curves:
            precision, recall, _ = precision_recall_curve(actual, scores)
            ap = average_precision_score(actual, scores)
            ax.step(recall, precision, where="post", label=f"{label} (AP = {ap:.3f})")
        ax.set(
            xlabel="Recall",
            ylabel="Precision",
            title=settings.title or "Precision-recall curve",
            xlim=(0, 1),
            ylim=(0, 1.05),
        )
        ax.legend(loc="lower left")
        plot = emit_plot(context, fig)
    log(f"precision-recall curve: {len(curves)} class curve(s)")
    return {"plot": plot}


CONFUSION_MATRIX = BlockDefinition.from_config_model(
    id="viz.confusion_matrix",
    category="Visualization",
    name="Confusion matrix",
    version="0.1.0",
    description="Show actual and predicted class counts for a fitted classifier as a heatmap.",
    config_model=TargetPlotConfig,
    inputs=_DATA_INPUTS,
    outputs=_PLOT_OUTPUTS,
)


def run_confusion_matrix(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    settings = TargetPlotConfig.model_validate(config)
    estimator, x, actual = _prediction_inputs(inputs, settings)
    labels = _class_labels(estimator, actual)
    predicted = estimator.predict(x)

    with plot_figure() as (fig, ax):
        ConfusionMatrixDisplay.from_predictions(
            actual, predicted, labels=labels, cmap="Blues", values_format="d", ax=ax
        )
        ax.tick_params(axis="x", labelrotation=45)
        ax.set_title(settings.title or "Confusion matrix")
        plot = emit_plot(context, fig)
    log(f"confusion matrix: {len(labels)} classes across {len(actual)} rows")
    return {"plot": plot}


RESIDUAL_PLOT = BlockDefinition.from_config_model(
    id="viz.residual_plot",
    category="Visualization",
    name="Residual plot",
    version="0.1.0",
    description="Plot observed minus predicted values against predictions from a fitted regressor.",
    config_model=TargetPlotConfig,
    inputs=_DATA_INPUTS,
    outputs=_PLOT_OUTPUTS,
)


def run_residual_plot(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    settings = TargetPlotConfig.model_validate(config)
    estimator, x, actual = _prediction_inputs(inputs, settings)
    if not is_regressor(estimator):
        raise TypeError("residual plots require a fitted regressor")

    actual_values = np.asarray(actual, dtype=float)
    predicted = np.asarray(estimator.predict(x), dtype=float)
    if predicted.shape != actual_values.shape:
        raise ValueError("residual plots require one prediction per row")
    with np.errstate(over="ignore", invalid="ignore"):
        residuals = actual_values - predicted
    if not np.isfinite(residuals).all():
        raise ValueError("residual plots require finite target, prediction, and residual values")

    with plot_figure() as (fig, ax):
        ax.scatter(predicted, residuals)
        ax.axhline(0, linestyle="--", color="gray")
        ax.set(
            xlabel="Predicted value",
            ylabel="Residual (actual - predicted)",
            title=settings.title or "Residual plot",
        )
        plot = emit_plot(context, fig)
    log(f"residual plot: {len(actual)} rows")
    return {"plot": plot}


class FeatureImportanceConfig(_PlotConfig):
    top_n: int = Field(default=20, ge=1, description="Maximum number of features to display.")


FEATURE_IMPORTANCE = BlockDefinition.from_config_model(
    id="viz.feature_importance",
    category="Visualization",
    name="Feature importance",
    version="0.1.0",
    description="Rank features by a fitted model's importances or absolute coefficients.",
    config_model=FeatureImportanceConfig,
    inputs=_MODEL_INPUTS,
    outputs=_PLOT_OUTPUTS,
)


def _feature_importances(estimator: Any) -> tuple[NDArray[np.float64], str]:
    # Pipelines do not delegate coef_/feature_importances_ to their final
    # step, so fall back to reading them there.
    final = estimator.steps[-1][1] if isinstance(estimator, Pipeline) and estimator.steps else None
    importances = getattr(estimator, "feature_importances_", None)
    if importances is None and final is not None:
        importances = getattr(final, "feature_importances_", None)
    if importances is not None:
        return np.asarray(importances, dtype=float), "Feature importance"

    coefficients = getattr(estimator, "coef_", None)
    if coefficients is None and final is not None:
        coefficients = getattr(final, "coef_", None)
    if coefficients is None:
        raise ValueError("feature importance requires a model with feature_importances_ or coef_")
    if issparse(coefficients):
        coefficients = coefficients.toarray()

    absolute = np.abs(np.asarray(coefficients, dtype=float))
    if absolute.ndim == 2 and absolute.shape[0]:
        return absolute.mean(axis=0), "Mean absolute coefficient"
    return absolute, "Absolute coefficient"


def run_feature_importance(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    settings = FeatureImportanceConfig.model_validate(config)
    estimator = as_model(inputs["model"]).estimator
    importances, axis_label = _feature_importances(estimator)
    if importances.ndim != 1 or not importances.size or not np.isfinite(importances).all():
        raise ValueError("feature importance requires one finite value per feature")

    names = getattr(estimator, "feature_names_in_", None)
    if isinstance(estimator, Pipeline) and len(estimator.steps) > 1:
        # Importances describe the final estimator's inputs. Preprocessing
        # may reorder, remove, or expand the original columns.
        names = None
        with suppress(AttributeError, TypeError, ValueError):
            names = estimator[:-1].get_feature_names_out()
    if names is None:
        names = [f"Feature {index + 1}" for index in range(len(importances))]
    if len(names) != len(importances):
        raise ValueError("the number of feature names and importance scores must match")

    order = np.argsort(-importances, kind="stable")[: settings.top_n]
    positions = range(len(order))
    height = min(12, max(3, 1.5 + 0.32 * len(order)))
    with plot_figure(figsize=(7, height)) as (fig, ax):
        ax.barh(positions, importances[order])
        ax.set_yticks(positions, [str(names[index]) for index in order])
        ax.invert_yaxis()
        ax.set(xlabel=axis_label, title=settings.title or "Feature importance")
        plot = emit_plot(context, fig)
    log(f"feature importance: showing {len(order)} of {len(importances)} features")
    return {"plot": plot}


DIAGNOSTIC_BLOCKS: tuple[BlockDefinition, ...] = (
    ROC_CURVE,
    PRECISION_RECALL_CURVE,
    CONFUSION_MATRIX,
    RESIDUAL_PLOT,
    FEATURE_IMPORTANCE,
)

DIAGNOSTIC_RUNNERS: dict[str, BlockRunnerLike] = {
    ROC_CURVE.id: run_roc_curve,
    PRECISION_RECALL_CURVE.id: run_precision_recall_curve,
    CONFUSION_MATRIX.id: run_confusion_matrix,
    RESIDUAL_PLOT.id: run_residual_plot,
    FEATURE_IMPORTANCE.id: run_feature_importance,
}
