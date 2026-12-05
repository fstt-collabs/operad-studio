"""Preprocessing that learns reusable state from training data."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field, field_validator
from sklearn.preprocessing import StandardScaler

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.inference import run_transform
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Model, as_dataset


class FitScalerConfig(BaseModel):
    columns: list[str] = Field(
        min_length=1,
        description="Numeric feature columns to scale. Leave the target column out.",
    )

    @field_validator("columns")
    @classmethod
    def _unique_columns(cls, columns: list[str]) -> list[str]:
        if len(set(columns)) != len(columns):
            raise ValueError("columns contain duplicate feature names")
        return columns


FIT_SCALER = BlockDefinition.from_config_model(
    id="features.fit_scaler",
    category="Prepare & transform",
    name="Fit Scaler",
    version="0.1.0",
    description="Standardize selected training columns and save the scaler for reuse.",
    config_model=FitScalerConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(
        Port(name="data", data_type=DATASET),
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)


def run_fit_scaler(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    """Fit a scaler on training rows and emit the transformed data and fitted state."""
    settings = FitScalerConfig.model_validate(config)
    data = as_dataset(inputs["data"])
    frame = data.frame
    if frame.empty:
        raise ValueError("fitting a scaler requires a dataset with rows and feature columns")
    if not frame.columns.is_unique:
        raise ValueError("training data contains duplicate column names")
    missing = [name for name in settings.columns if name not in frame.columns]
    if missing:
        raise ValueError(f"missing feature columns: {', '.join(missing)}")
    for column in settings.columns:
        dtype = frame[column].dtype
        if not pd.api.types.is_numeric_dtype(dtype) or pd.api.types.is_bool_dtype(dtype):
            raise ValueError(f"Fit Scaler requires numeric column {column!r}")

    scaler = StandardScaler().fit(frame.loc[:, settings.columns])
    transformed = run_transform(
        config={"features": settings.columns}, inputs={"data": data, "model": Model(scaler)}
    )["data"]
    ref = context.emit_artifact(pickle.dumps(scaler), kind="sklearn.transformer")
    log(f"fitted StandardScaler on {len(frame)} rows and {len(settings.columns)} columns")
    return {"data": transformed, "model": Model(scaler, artifact=ref), "model_file": ref}
