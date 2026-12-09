"""Rank candidate models using one labelled evaluation dataset."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from statistics import mean, pstdev
from typing import Any, Literal, cast

import pandas as pd
from pydantic import BaseModel, Field
from sklearn.base import is_classifier, is_regressor
from sklearn.metrics import get_scorer
from sklearn.model_selection import BaseCrossValidator, check_cv

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, Port, visible_when
from operad_studio.blocks.cross_validation import evaluate_folds
from operad_studio.blocks.evaluation import split_xy
from operad_studio.blocks.types import DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_dataset, as_model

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
    mode: Literal["holdout", "cross_validation"] = Field(
        default="holdout",
        description="Score fitted models on holdout rows or refit them on shared folds.",
    )
    cv: int = Field(
        default=5,
        ge=2,
        le=20,
        description="Number of folds in cross-validation mode.",
        json_schema_extra=visible_when(mode=["cross_validation"]),
    )
    candidate_names: dict[str, str] = Field(
        default_factory=dict,
        description="Optional names keyed by source block ID and output port, e.g. train.model.",
    )


COMPARE_MODELS = BlockDefinition.from_config_model(
    id="eval.compare_models",
    category="Evaluation",
    name="Compare Models",
    version="0.1.0",
    description="Rank models on a shared holdout dataset or identical cross-validation folds.",
    config_model=CompareModelsConfig,
    inputs=(
        Port(name="data", data_type=DATASET),
        Port(name="models", data_type=MODEL, repeatable=True),
    ),
    outputs=(Port(name="table", data_type=DATASET),),
)


def _validate_candidates(candidates: Mapping[str, Model], metric: ComparisonMetric) -> None:
    if len(candidates) < 2:
        raise ValueError("model comparison requires at least two named candidates")
    if any(not name.strip() or name != name.strip() for name in candidates):
        raise ValueError("candidate names must be non-empty and have no surrounding whitespace")
    regression = metric in _LOSS_SCORERS or metric == "r2"
    matches_task = is_regressor if regression else is_classifier
    expected = "a regressor" if regression else "a classifier"
    for name, model in candidates.items():
        if not matches_task(model.estimator):
            raise ValueError(f"candidate {name!r} must be {expected} to use {metric}")


def _rank_table(frame: pd.DataFrame, *, loss: bool) -> Dataset:
    ranks = frame["score"].rank(method="min", ascending=loss).astype("Int64")
    frame.insert(0, "rank", ranks)
    return Dataset(frame.sort_values(["rank", "candidate"], ignore_index=True))


def compare_holdout(
    candidates: Mapping[str, Model], data: Dataset, config: CompareModelsConfig
) -> Dataset:
    """Score fitted candidates on the same holdout rows without refitting them."""
    metric = config.metric
    _validate_candidates(candidates, metric)
    X, y = split_xy(data.frame, config.target, config.features)
    loss = metric in _LOSS_SCORERS
    scorer = get_scorer(_LOSS_SCORERS.get(metric, metric))

    scores: dict[str, float] = {}
    for name, model in candidates.items():
        try:
            score = float(scorer(model.estimator, X, y))
            if not math.isfinite(score):
                raise ValueError("metric is undefined for the evaluation data")
        except Exception as exc:
            message = f"candidate {name!r} could not be scored using {metric}: {exc}"
            raise ValueError(message) from exc
        scores[name] = -score if loss else score

    return _rank_table(
        pd.DataFrame({"candidate": list(scores), "metric": metric, "score": list(scores.values())}),
        loss=loss,
    )


def _compare_cv(
    candidates: Mapping[str, Model],
    data: Dataset,
    config: CompareModelsConfig,
    log: Callable[[str], None],
) -> Dataset:
    metric = config.metric
    _validate_candidates(candidates, metric)
    X, y = split_xy(data.frame, config.target, config.features)
    loss = metric in _LOSS_SCORERS
    cv = cast(BaseCrossValidator, check_cv(config.cv, y, classifier=not (loss or metric == "r2")))
    splits = tuple(cv.split(X, y))
    log(f"Comparing {len(candidates)} models on {len(splits)} shared folds")

    rows = []
    for name, model in candidates.items():

        def log_fold(message: str, candidate: str = name) -> None:
            log(f"{candidate}: {message}")

        scores = evaluate_folds(
            model.estimator,
            X,
            y,
            splits=splits,
            scoring=_LOSS_SCORERS.get(metric, metric),
            log=log_fold,
        )
        successful = [score for score in scores if score is not None]
        failed = len(splits) - len(successful)
        if failed:
            log(f"{name}: {failed} of {len(splits)} folds failed; candidate is unranked")
        rows.append(
            {
                "candidate": name,
                "metric": metric,
                "score": None if failed else mean(successful),
                "score_std": None if failed else pstdev(successful),
                "successful_folds": len(successful),
                "failed_folds": failed,
            }
        )
    return _rank_table(pd.DataFrame(rows), loss=loss)


def run_compare_models(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    settings = CompareModelsConfig.model_validate(config)
    sources = [
        f"{binding.block}.{binding.port}" for binding in context.repeatable_inputs.get("models", ())
    ]
    if len(sources) != len(set(sources)):
        raise ValueError("connect each candidate model output only once")
    unknown = settings.candidate_names.keys() - set(sources)
    if unknown:
        raise ValueError(
            f"candidate names reference unconnected outputs: {', '.join(sorted(unknown))}"
        )

    names = [settings.candidate_names.get(source, source) for source in sources]
    if len(names) != len(set(names)):
        raise ValueError("candidate names must be unique")
    candidates = {
        name: as_model(model) for name, model in zip(names, inputs["models"], strict=True)
    }
    data = as_dataset(inputs["data"])
    if settings.mode == "cross_validation":
        table = _compare_cv(candidates, data, settings, log)
    else:
        log(f"Comparing {len(candidates)} fitted models on {len(data.frame)} holdout rows")
        table = compare_holdout(candidates, data, settings)
    return {"table": table}
