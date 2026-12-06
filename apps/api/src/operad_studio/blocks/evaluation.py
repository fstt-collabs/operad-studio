"""Evaluation blocks: classification and regression metrics plus cross-validation.

Each block receives a fitted :class:`~operad_studio.blocks.values.Model` and a
labelled :class:`~operad_studio.blocks.values.Dataset`, computes the requested
scores, and emits a :class:`~operad_studio.blocks.values.Metrics` value that
downstream diagnostic or export blocks can consume.

Supported blocks
----------------
``eval.classification_metrics``
    Accuracy, precision, recall, F1 (macro-averaged) and ROC-AUC for binary
    and multiclass classifiers.

``eval.regression_metrics``
    MAE, MSE, RMSE, R², and MAPE for regression estimators.

``eval.cross_validate``
    K-fold cross-validation with fold counts and a summary of successful scores.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from math import isfinite
from statistics import mean, pstdev
from typing import Any, Literal, cast

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sklearn.base import is_classifier
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import BaseCrossValidator, check_cv
from sklearn.pipeline import Pipeline

from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.cross_validation import evaluate_folds
from operad_studio.blocks.types import DATASET, METRICS, MODEL
from operad_studio.blocks.values import Metrics, Model, as_dataset, as_model

# ---------------------------------------------------------------------------
# Config models
# ---------------------------------------------------------------------------


class ClassificationMetricsConfig(BaseModel):
    target: str = Field(min_length=1, description="Column with the true class labels.")
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns to pass to the estimator; empty uses all columns except target."
        ),
    )
    average: Literal["macro", "micro", "weighted", "binary"] = Field(
        default="macro",
        description="Averaging strategy for precision, recall, and F1.",
    )
    roc_auc: bool = Field(
        default=True,
        description=(
            "Compute ROC-AUC. Requires the estimator to expose predict_proba; "
            "set to False for estimators that do not."
        ),
    )


class RegressionMetricsConfig(BaseModel):
    target: str = Field(min_length=1, description="Column with the true continuous target.")
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns to pass to the estimator; empty uses all columns except target."
        ),
    )
    mape: bool = Field(
        default=False,
        description=(
            "Also compute mean absolute percentage error. "
            "Undefined when any true value is zero; set to False to skip it."
        ),
    )


class CrossValidateConfig(BaseModel):
    target: str = Field(min_length=1, description="Column with the target variable.")
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns to pass to the estimator; empty uses all columns except target."
        ),
    )
    cv: int = Field(default=5, ge=2, le=20, description="Number of cross-validation folds.")
    scoring: Literal[
        "accuracy",
        "f1_macro",
        "f1_weighted",
        "roc_auc",
        "r2",
        "neg_mean_squared_error",
        "neg_mean_absolute_error",
    ] = Field(
        default="accuracy",
        description="Scikit-learn scoring metric. Error scores are reported as nonnegative losses.",
    )


# ---------------------------------------------------------------------------
# Block definitions
# ---------------------------------------------------------------------------

CLASSIFICATION_METRICS = BlockDefinition.from_config_model(
    id="eval.classification_metrics",
    category="Evaluation",
    name="Classification Metrics",
    version="0.1.0",
    description=(
        "Compute accuracy, precision, recall, F1, and optionally ROC-AUC "
        "for a fitted classifier against a labelled dataset."
    ),
    config_model=ClassificationMetricsConfig,
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
    ),
    outputs=(Port(name="metrics", data_type=METRICS),),
)

REGRESSION_METRICS = BlockDefinition.from_config_model(
    id="eval.regression_metrics",
    category="Evaluation",
    name="Regression Metrics",
    version="0.1.0",
    description=(
        "Compute MAE, MSE, RMSE, R², and optionally MAPE "
        "for a fitted regressor against a labelled dataset."
    ),
    config_model=RegressionMetricsConfig,
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
    ),
    outputs=(Port(name="metrics", data_type=METRICS),),
)

CROSS_VALIDATE = BlockDefinition.from_config_model(
    id="eval.cross_validate",
    category="Evaluation",
    name="Cross-Validate",
    version="0.3.0",
    description=(
        "Refit an estimator on each training fold and report successful and failed folds, "
        "plus the mean and standard deviation of successful scores. "
        "An optional preprocessor is refitted on each training fold."
    ),
    config_model=CrossValidateConfig,
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
        Port(name="preprocessor", data_type=MODEL, required=False),
    ),
    outputs=(Port(name="metrics", data_type=METRICS),),
)

EVAL_BLOCKS: tuple[BlockDefinition, ...] = (
    CLASSIFICATION_METRICS,
    REGRESSION_METRICS,
    CROSS_VALIDATE,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def split_xy(
    frame: pd.DataFrame, target: str, features: list[str] | None = None
) -> tuple[pd.DataFrame, pd.Series]:
    """Return (X, y) after validating the dataset, target, and feature columns."""
    if frame.empty:
        raise ValueError("cannot evaluate on an empty dataset")
    if target not in frame.columns:
        raise ValueError(
            f"target column {target!r} not found; available columns: {list(frame.columns)}"
        )
    if features:
        if len(set(features)) != len(features):
            raise ValueError("features contain duplicate column names")
        if target in features:
            raise ValueError(f"target column {target!r} cannot also be a feature")
        missing = [col for col in features if col not in frame.columns]
        if missing:
            raise ValueError(f"missing feature columns: {', '.join(missing)}")
        x = cast(pd.DataFrame, frame[features])
    else:
        x = frame.drop(columns=[target])
    if x.empty or len(x.columns) == 0:
        raise ValueError("at least one feature column is required")
    # Estimators may transform their input in place (e.g. StandardScaler
    # with copy=False); never hand them a view of the caller's dataset.
    return x.copy(), cast(pd.Series, frame[target])


def _finite(score: float) -> float | None:
    """Return the score, or ``None`` when it is undefined (NaN or infinite)."""
    return score if isfinite(score) else None


def _format_score(score: float | None) -> str:
    return f"{score:.4f}" if score is not None else "undefined"


def _with_fold_preprocessing(estimator: Any, preprocessor: Model, features: pd.Index) -> Pipeline:
    """Build a pipeline that scikit-learn can clone and refit on each fold."""
    transformer = preprocessor.estimator
    if not (
        callable(getattr(transformer, "fit", None))
        and callable(getattr(transformer, "transform", None))
    ):
        raise TypeError("preprocessor must support fit and transform")
    if not features.is_unique:
        raise ValueError("features contain duplicate column names")

    fitted_columns = getattr(transformer, "feature_names_in_", None)
    if fitted_columns is not None:
        columns = list(fitted_columns)
        missing = [str(name) for name in columns if name not in features]
        if missing:
            raise ValueError(
                f"preprocessor columns missing from evaluation features: {', '.join(missing)}"
            )
        remaining = [name for name in features if name not in columns]
        transformer = ColumnTransformer(
            [("unscaled", "passthrough", remaining), ("selected", transformer, columns)]
        )
    elif (
        n_features := getattr(transformer, "n_features_in_", None)
    ) is not None and n_features != len(features):
        raise ValueError(
            f"preprocessor was fitted on {n_features} features without column names, "
            f"but the evaluation data has {len(features)} feature columns"
        )
    return Pipeline([("preprocess", transformer), ("estimator", estimator)])


# ---------------------------------------------------------------------------
# Runners
# ---------------------------------------------------------------------------


def run_classification_metrics(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    """Compute classification metrics for a fitted classifier."""
    from sklearn.metrics import (
        accuracy_score,
        f1_score,
        precision_score,
        recall_score,
        roc_auc_score,
    )

    cfg = ClassificationMetricsConfig.model_validate(config)
    model = as_model(inputs["model"])
    dataset = as_dataset(inputs["data"])

    X, y_true = split_xy(dataset.frame, cfg.target, cfg.features)
    estimator = model.estimator

    classes = getattr(estimator, "classes_", None)
    if classes is not None:
        unseen = [label for label in pd.unique(y_true) if label not in list(classes)]
        if unseen:
            raise ValueError(
                f"target values contain labels the classifier was not trained on: {list(unseen)}"
            )

    log(f"predicting {len(X)} samples with {type(estimator).__name__}")
    y_pred = estimator.predict(X)

    average = cfg.average
    zero_div = cast(Any, 0)
    scores: dict[str, float | None] = {
        "accuracy": _finite(float(accuracy_score(y_true, y_pred))),
        "precision": _finite(
            float(precision_score(y_true, y_pred, average=average, zero_division=zero_div))
        ),
        "recall": _finite(
            float(recall_score(y_true, y_pred, average=average, zero_division=zero_div))
        ),
        "f1": _finite(float(f1_score(y_true, y_pred, average=average, zero_division=zero_div))),
    }
    log(
        f"accuracy={_format_score(scores['accuracy'])} "
        f"f1={_format_score(scores['f1'])} (average={average})"
    )

    if cfg.roc_auc:
        try:
            if hasattr(estimator, "predict_proba"):
                y_score = estimator.predict_proba(X)
                classes = estimator.classes_
                if len(classes) == 2:
                    # Binary: use probability of the positive class.
                    y_score = y_score[:, 1]
                    auc = _finite(float(roc_auc_score(y_true, y_score)))
                else:
                    auc = _finite(
                        float(roc_auc_score(y_true, y_score, multi_class="ovr", average=average))
                    )
            else:
                log("estimator has no predict_proba; skipping ROC-AUC")
                auc = None
        except Exception as exc:
            log(f"ROC-AUC could not be computed: {exc}")
            auc = None
        scores["roc_auc"] = auc

    return {"metrics": Metrics(values=scores)}


def run_regression_metrics(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    """Compute regression metrics for a fitted regressor."""
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

    cfg = RegressionMetricsConfig.model_validate(config)
    model = as_model(inputs["model"])
    dataset = as_dataset(inputs["data"])

    X, y_true = split_xy(dataset.frame, cfg.target, cfg.features)
    estimator = model.estimator

    log(f"predicting {len(X)} samples with {type(estimator).__name__}")
    y_pred = estimator.predict(X)

    mse = float(mean_squared_error(y_true, y_pred))
    scores: dict[str, float | None] = {
        "mae": _finite(float(mean_absolute_error(y_true, y_pred))),
        "mse": _finite(mse),
        "rmse": _finite(float(np.sqrt(mse))),
        "r2": _finite(float(r2_score(y_true, y_pred))),
    }
    log(f"r2={_format_score(scores['r2'])} rmse={_format_score(scores['rmse'])}")

    if cfg.mape:
        y_true_arr = np.asarray(y_true, dtype=float)
        if np.any(y_true_arr == 0):
            log("true values contain zeros; MAPE is undefined — reporting None")
            scores["mape"] = None
        else:
            scores["mape"] = _finite(
                float(np.mean(np.abs((y_true_arr - y_pred) / y_true_arr)) * 100)
            )

    return {"metrics": Metrics(values=scores)}


def run_cross_validate(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    """Report fold outcomes and summarize only finite scores."""
    cfg = CrossValidateConfig.model_validate(config)
    model = as_model(inputs["model"])
    dataset = as_dataset(inputs["data"])

    X, y = split_xy(dataset.frame, cfg.target, cfg.features)
    estimator = model.estimator
    classifier = is_classifier(estimator)
    if "preprocessor" in inputs:
        preprocessor = as_model(inputs["preprocessor"])
        estimator = _with_fold_preprocessing(estimator, preprocessor, X.columns)
        log("refitting preprocessing inside each training fold")
    metric_name = cfg.scoring.removeprefix("neg_")
    cv = cast(BaseCrossValidator, check_cv(cfg.cv, y, classifier=classifier))

    log(
        f"running {cfg.cv}-fold cross-validation "
        f"with scoring={metric_name!r} on {type(estimator).__name__}"
    )

    fold_scores = evaluate_folds(
        estimator, X, y, splits=cv.split(X, y), scoring=cfg.scoring, log=log
    )
    successful = [score for score in fold_scores if score is not None]
    failed = len(fold_scores) - len(successful)
    mean_score = mean(successful) if successful else None
    std_score = pstdev(successful) if successful else None
    log(f"Cross-validation folds: {len(successful)} successful, {failed} failed")
    if mean_score is None or std_score is None:
        log(f"{metric_name}: no valid fold scores")
    else:
        log(f"{metric_name}: mean={mean_score:.4f} std={std_score:.4f}")

    scores: dict[str, float | None] = {
        f"{metric_name}_mean": mean_score,
        f"{metric_name}_std": std_score,
        "successful_folds": float(len(successful)),
        "failed_folds": float(failed),
    }
    return {"metrics": Metrics(values=scores)}


EVAL_RUNNERS: dict[str, Any] = {
    "eval.classification_metrics": run_classification_metrics,
    "eval.regression_metrics": run_regression_metrics,
    "eval.cross_validate": run_cross_validate,
}
