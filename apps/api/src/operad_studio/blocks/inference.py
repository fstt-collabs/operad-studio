"""Apply fitted estimators to tabular datasets."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from scipy.sparse import issparse

from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_dataset

_INPUTS = (Port(name="data", data_type=DATASET), Port(name="model", data_type=MODEL))
_OUTPUTS = (Port(name="data", data_type=DATASET),)


class InferenceConfig(BaseModel):
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns in training order. Leave empty to use the fitted feature names "
            "when available, or all columns otherwise."
        ),
    )


class PredictConfig(InferenceConfig):
    prediction_column: str = Field(
        default="prediction", pattern=r"\S", description="Name of the new prediction column."
    )


class PredictProbaConfig(InferenceConfig):
    probability_prefix: str = Field(
        default="probability_",
        pattern=r"\S",
        description="Prefix followed by the class label for each new probability column.",
    )


PREDICT = BlockDefinition.from_config_model(
    id="model.predict",
    category="Inference",
    name="Predict",
    version="0.1.0",
    description="Append a fitted estimator's predictions to the dataset.",
    config_model=PredictConfig,
    inputs=_INPUTS,
    outputs=_OUTPUTS,
)

PREDICT_PROBA = BlockDefinition.from_config_model(
    id="model.predict_proba",
    category="Inference",
    name="Predict probabilities",
    version="0.1.0",
    description="Append a fitted classifier's probability for each class to the dataset.",
    config_model=PredictProbaConfig,
    inputs=_INPUTS,
    outputs=_OUTPUTS,
)

TRANSFORM = BlockDefinition.from_config_model(
    id="model.transform",
    category="Inference",
    name="Apply fitted transform",
    version="0.1.0",
    description="Replace feature columns using a fitted transformer and keep other columns.",
    config_model=InferenceConfig,
    inputs=_INPUTS,
    outputs=_OUTPUTS,
)

INFERENCE_BLOCKS = (PREDICT, PREDICT_PROBA, TRANSFORM)


def _inference_input(
    inputs: Mapping[str, Any], feature_names: list[str]
) -> tuple[pd.DataFrame, pd.DataFrame, Any]:
    model = inputs["model"]
    if not isinstance(model, Model):
        raise TypeError(f"expected a Model for the model port, got {type(model).__name__}")

    frame = as_dataset(inputs["data"]).frame
    if frame.empty:
        raise ValueError("inference requires a dataset with rows and feature columns")
    if not frame.columns.is_unique or len(set(feature_names)) != len(feature_names):
        raise ValueError("features contain duplicate column names")

    estimator = model.estimator
    columns = feature_names or list(getattr(estimator, "feature_names_in_", frame.columns))
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"missing feature columns: {', '.join(map(str, missing))}")
    # An estimator may modify its input, for example StandardScaler(copy=False).
    return frame, frame.loc[:, columns].copy(), estimator


def _apply(estimator: Any, method_name: str, features: pd.DataFrame) -> Any:
    method = getattr(estimator, method_name, None)
    if not callable(method):
        raise TypeError(f"{type(estimator).__name__} does not support {method_name}")
    return method(features)


def run_predict(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Append a single prediction per input row."""
    settings = PredictConfig.model_validate(config)
    frame, features, estimator = _inference_input(inputs, settings.features)
    column = settings.prediction_column
    if column in frame.columns:
        raise ValueError(f"output column {column!r} already exists")
    values = np.asarray(_apply(estimator, "predict", features))
    if values.shape != (len(frame),):
        raise ValueError("predict must return one value per input row")

    output = frame.copy()
    output[column] = values
    return {"data": Dataset(output)}


def run_predict_proba(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Append probability columns in the fitted classifier's class order."""
    settings = PredictProbaConfig.model_validate(config)
    frame, features, estimator = _inference_input(inputs, settings.features)
    predicted = _apply(estimator, "predict_proba", features)
    classes = np.asarray(getattr(estimator, "classes_", None))
    if classes.ndim != 1 or not classes.size:
        raise ValueError("predict_proba requires a fitted classifier with one set of class labels")
    values = np.asarray(predicted)
    if values.shape != (len(frame), len(classes)):
        raise ValueError("predict_proba must return one probability per input row and class")

    columns = [f"{settings.probability_prefix}{label}" for label in classes]
    if len(set(columns)) != len(columns):
        raise ValueError("class labels produce duplicate probability column names")
    conflicts = [column for column in columns if column in frame.columns]
    if conflicts:
        raise ValueError(f"probability columns already exist: {', '.join(conflicts)}")

    probabilities = pd.DataFrame(values, columns=columns, index=frame.index)
    return {"data": Dataset(pd.concat([frame, probabilities], axis=1))}


def run_transform(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    """Replace selected features with the fitted transformer's output."""
    settings = InferenceConfig.model_validate(config)
    frame, features, estimator = _inference_input(inputs, settings.features)
    result = _apply(estimator, "transform", features)
    sparse = issparse(result)
    values = result if sparse or isinstance(result, pd.DataFrame) else np.asarray(result)
    if values.ndim != 2 or values.shape[0] != len(frame):
        raise ValueError("transform must return a feature matrix with one row per input row")

    if isinstance(values, pd.DataFrame):
        transformed = values.set_axis(frame.index)
    else:
        get_names: Callable[[], Iterable[str]] | None = getattr(
            estimator, "get_feature_names_out", None
        )
        columns: list[str] = []
        if callable(get_names):
            with suppress(AttributeError, TypeError, ValueError):
                # Some estimators expose the method but cannot name outputs, e.g. a
                # pipeline whose first step has no get_feature_names_out.
                columns = [str(name) for name in get_names()]
        if len(columns) != values.shape[1]:
            columns = [f"feature_{number}" for number in range(1, values.shape[1] + 1)]
        if sparse:
            transformed = pd.DataFrame.sparse.from_spmatrix(
                values, index=frame.index, columns=columns
            )
        else:
            transformed = pd.DataFrame(values, index=frame.index, columns=columns)

    if not transformed.columns.is_unique:
        raise ValueError("transform produced duplicate feature names")
    remaining = frame.drop(columns=features.columns)
    conflicts = transformed.columns.intersection(remaining.columns)
    if len(conflicts):
        raise ValueError(f"transformed columns already exist: {', '.join(map(str, conflicts))}")
    return {"data": Dataset(pd.concat([remaining, transformed], axis=1))}


INFERENCE_RUNNERS: dict[str, BlockRunnerLike] = {
    PREDICT.id: run_predict,
    PREDICT_PROBA.id: run_predict_proba,
    TRANSFORM.id: run_transform,
}
