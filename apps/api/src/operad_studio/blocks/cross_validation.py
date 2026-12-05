"""Score an estimator on explicit cross-validation folds."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any

import pandas as pd
from numpy.typing import NDArray
from sklearn.base import clone
from sklearn.metrics import get_scorer


def evaluate_folds(
    estimator: Any,
    X: pd.DataFrame,
    y: pd.Series,
    *,
    splits: Iterable[tuple[NDArray, NDArray]],
    scoring: str,
    log: Callable[[str], None],
) -> tuple[float | None, ...]:
    """Return one reported score per split; ``None`` marks a failed fold."""
    scorer = get_scorer(scoring)
    is_loss = scoring.startswith("neg_")
    scores: list[float | None] = []
    for fold, (train, test) in enumerate(splits, start=1):
        try:
            model: Any = clone(estimator)
        except Exception as error:
            log(f"Fold {fold} failed during cloning: {type(error).__name__}: {error}")
            scores.append(None)
            continue
        try:
            model.fit(X.iloc[train], y.iloc[train])
        except Exception as error:
            log(f"Fold {fold} failed during fit: {type(error).__name__}: {error}")
            scores.append(None)
            continue
        try:
            score = float(scorer(model, X.iloc[test], y.iloc[test]))
            if not math.isfinite(score):
                raise ValueError(f"scorer returned a non-finite value ({score})")
        except Exception as error:
            log(f"Fold {fold} failed during scoring: {type(error).__name__}: {error}")
            scores.append(None)
            continue
        scores.append(-score if is_loss else score)
    return tuple(scores)
