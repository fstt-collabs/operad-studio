"""Rank candidate models using one labelled evaluation dataset."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field
from sklearn.base import is_classifier, is_regressor
from sklearn.metrics import get_scorer

from operad_studio.blocks.evaluation import split_xy
from operad_studio.blocks.values import Dataset, Model

ComparisonMetric = Literal[
    "accuracy",
    "f1_macro",
    "f1_weighted",
    "roc_auc",
    "roc_auc_ovr",
    "r2",
    "mean_squared_error",
    "mean_absolute_error",
]

_LOSS_SCORERS = {
    "mean_squared_error": "neg_mean_squared_error",
    "mean_absolute_error": "neg_mean_absolute_error",
}


class CompareModelsConfig(BaseModel):
    target: str = Field(min_length=1, description="Column with the true target values.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns to evaluate. Leave empty to use all columns except target.",
    )
    metric: ComparisonMetric = Field(
        default="accuracy",
        description="Score used to rank candidates. Lower error scores rank first.",
    )


def compare_holdout(
    candidates: Mapping[str, Model], data: Dataset, config: CompareModelsConfig
) -> Dataset:
    """Score fitted candidates on the same holdout rows without refitting them."""
    if len(candidates) < 2:
        raise ValueError("model comparison requires at least two named candidates")
    if any(not name.strip() or name != name.strip() for name in candidates):
        raise ValueError("candidate names must be non-empty and have no surrounding whitespace")

    X, y = split_xy(data.frame, config.target, config.features)
    metric = config.metric
    loss = metric in _LOSS_SCORERS
    scorer = get_scorer(_LOSS_SCORERS.get(metric, metric))
    regression = loss or metric == "r2"
    matches_task = is_regressor if regression else is_classifier
    expected = "a regressor" if regression else "a classifier"

    scores: dict[str, float] = {}
    for name, model in candidates.items():
        if not matches_task(model.estimator):
            raise ValueError(f"candidate {name!r} must be {expected} to use {metric}")
        try:
            score = float(scorer(model.estimator, X, y))
            if not math.isfinite(score):
                raise ValueError("metric is undefined for the evaluation data")
        except Exception as exc:
            message = f"candidate {name!r} could not be scored using {metric}: {exc}"
            raise ValueError(message) from exc
        scores[name] = -score if loss else score

    ranked = sorted(scores, key=lambda name: (scores[name] if loss else -scores[name], name))
    frame = pd.DataFrame(
        {"candidate": ranked, "metric": metric, "score": [scores[name] for name in ranked]}
    )
    frame.insert(0, "rank", frame["score"].rank(method="min", ascending=loss).astype(int))
    return Dataset(frame)
