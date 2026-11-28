"""Apply fitted estimators to tabular datasets."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_dataset

_INPUTS = (Port(name="data", data_type=DATASET), Port(name="model", data_type=MODEL))
_OUTPUTS = (Port(name="data", data_type=DATASET),)


class _InferenceConfig(BaseModel):
    features: list[str] = Field(
        default_factory=list,
        description=(
            "Feature columns in training order. Leave empty to use the fitted feature names "
            "when available, or all columns otherwise."
        ),
    )


class PredictConfig(_InferenceConfig):
    prediction_column: str = Field(
        default="prediction", pattern=r"\S", description="Name of the new prediction column."
    )


PREDICT = BlockDefinition.from_config_model(
    id="model.predict",
    name="Predict",
    version="0.1.0",
    description="Append a fitted estimator's predictions to the dataset.",
    config_model=PredictConfig,
    inputs=_INPUTS,
    outputs=_OUTPUTS,
)

INFERENCE_BLOCKS = (PREDICT,)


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


INFERENCE_RUNNERS: dict[str, BlockRunnerLike] = {PREDICT.id: run_predict}
