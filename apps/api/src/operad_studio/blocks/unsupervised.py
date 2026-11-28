"""Unsupervised model training blocks backed by scikit-learn."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Model, as_dataset

LogSink = Callable[[str], None]

_MODEL_INPUTS = (Port(name="data", data_type=DATASET),)
_MODEL_OUTPUTS = (
    Port(name="model", data_type=MODEL),
    Port(name="model_file", data_type=ARTIFACT),
)


class _UnsupervisedTrainConfig(BaseModel):
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to fit on; empty uses all numeric columns.",
    )


def _resolve_features(frame: pd.DataFrame, *, features: list[str]) -> pd.DataFrame:
    if frame.empty:
        raise ValueError("cannot fit on an empty dataset")

    if features:
        if len(set(features)) != len(features):
            raise ValueError("features contain duplicate column names")
        missing = [column for column in features if column not in frame.columns]
        if missing:
            raise ValueError(f"missing columns: {', '.join(missing)}")
        feature_columns = list(features)
    else:
        feature_columns = [str(column) for column in frame.select_dtypes(include="number").columns]

    if not feature_columns:
        raise ValueError("at least one feature column is required")

    selected: pd.DataFrame = frame[feature_columns]  # type: ignore[assignment]
    if bool(selected.isna().any().any()):
        raise ValueError("feature columns contain missing values")
    return selected


def _fit_unsupervised(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
    config_type: type[Any],
    build_estimator: Callable[[Any], Any],
) -> Mapping[str, Any]:
    settings = config_type.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    x = _resolve_features(frame, features=settings.features)
    estimator = build_estimator(settings)
    estimator.fit(x)
    ref: ArtifactRef = context.emit_artifact(pickle.dumps(estimator), kind="sklearn.model")
    log(
        f"fitted {type(estimator).__name__} on {len(frame)} rows "
        f"({len(x.columns)} features) as {ref.id}"
    )
    return {"model": Model(estimator, artifact=ref), "model_file": ref}


UNSUPERVISED_BLOCKS: tuple[BlockDefinition, ...] = ()
UNSUPERVISED_RUNNERS: dict[str, BlockRunnerLike] = {}
