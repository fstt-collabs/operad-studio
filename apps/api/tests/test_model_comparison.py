"""Verify how Compare Models scores and ranks candidates."""

from typing import ClassVar

import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.tree import DecisionTreeClassifier

from operad_studio.blocks.comparison import CompareModelsConfig, compare_holdout, run_compare_models
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.registry import builtin_registry, builtin_runner_registry
from operad_studio.blocks.types import DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus
from operad_studio.pipelines.models import InputBinding


def test_holdout_uses_fitted_candidates_and_ranks_ties() -> None:
    X = pd.DataFrame({"feature": [0, 1, 2, 3]})
    y = [0, 0, 1, 1]
    tree = DecisionTreeClassifier(random_state=0).fit(X, y)
    baseline = DummyClassifier(strategy="constant", constant=0).fit(X, y)
    data = Dataset(X.assign(target=[1, 1, 0, 0], ignored=[5, 6, 7, 8]))

    ranked = compare_holdout(
        {"Tree": Model(tree), "Baseline Z": Model(baseline), "Baseline A": Model(baseline)},
        data,
        CompareModelsConfig(target="target", features=["feature"]),
    ).frame

    assert ranked["candidate"].tolist() == ["Baseline A", "Baseline Z", "Tree"]
    assert ranked["score"].tolist() == [0.5, 0.5, 0.0]
    assert ranked["rank"].tolist() == [1, 1, 3]
    assert tree.predict(X).tolist() == y


def test_holdout_reports_positive_loss_and_ranks_lower_first() -> None:
    X = pd.DataFrame({"feature": [0, 1, 2]})
    y = [0.0, 1.0, 2.0]
    data = Dataset(X.assign(target=y))
    closer = DummyRegressor(strategy="constant", constant=1).fit(X, y)
    farther = DummyRegressor(strategy="constant", constant=4).fit(X, y)

    ranked = compare_holdout(
        {"Farther": Model(farther), "Closer": Model(closer)},
        data,
        CompareModelsConfig(target="target", metric="mean_absolute_error"),
    ).frame

    assert ranked["candidate"].tolist() == ["Closer", "Farther"]
    assert ranked["metric"].tolist() == ["mean_absolute_error"] * 2
    assert ranked["score"].tolist() == pytest.approx([2 / 3, 3])
    assert ranked["rank"].tolist() == [1, 2]


def test_holdout_identifies_incompatible_candidate() -> None:
    X = pd.DataFrame({"feature": [0, 1, 2]})
    y = [0, 1, 1]
    data = Dataset(X.assign(target=y))
    tree = DecisionTreeClassifier(random_state=0).fit(X, y)
    regressor = DummyRegressor().fit(X, y)

    with pytest.raises(ValueError, match="candidate 'Regressor' must be a classifier"):
        compare_holdout(
            {"Tree": Model(tree), "Regressor": Model(regressor)},
            data,
            CompareModelsConfig(target="target"),
        )


@pytest.mark.parametrize("reverse", [False, True])
def test_compare_models_names_follow_connections_through_pipeline(reverse: bool) -> None:
    X = pd.DataFrame({"feature": [0, 1, 2, 3]})
    y = [0, 0, 1, 1]
    tree = DecisionTreeClassifier(random_state=0).fit(X, y)
    baseline = DummyClassifier(strategy="constant", constant=0).fit(X, y)
    registry = builtin_registry()
    registry.register(
        BlockDefinition(
            id="test.candidates",
            name="Candidates",
            version="1",
            outputs=(
                Port(name="data", data_type=DATASET),
                Port(name="tree", data_type=MODEL),
                Port(name="baseline", data_type=MODEL),
            ),
        )
    )
    runners = builtin_runner_registry()
    runners.register(
        "test.candidates",
        lambda **_: {
            "data": Dataset(X.assign(target=y)),
            "tree": Model(tree),
            "baseline": Model(baseline),
        },
    )
    links = [
        {
            "source": {"block": "candidates", "port": model},
            "target": {"block": "compare", "port": "models", "slot": model},
        }
        for model in ("tree", "baseline")
    ]
    if reverse:
        links.reverse()
    links.append(
        {
            "source": {"block": "candidates", "port": "data"},
            "target": {"block": "compare", "port": "data"},
        }
    )
    pipeline = PipelineManager(registry).parse(
        {
            "name": "Compare holdout",
            "links": links,
            "blocks": [
                {"id": "candidates", "block": "test.candidates"},
                {
                    "id": "compare",
                    "block": "eval.compare_models",
                    "config": {
                        "target": "target",
                        "candidate_names": {"candidates.tree": "Decision tree"},
                    },
                },
            ],
        }
    )
    executor = PipelineExecutor(runners)
    try:
        result = executor.run(pipeline)
    finally:
        executor.close()

    assert result.status == RunStatus.SUCCEEDED
    table = result.results[-1].outputs["table"].frame
    assert table["candidate"].tolist() == ["Decision tree", "candidates.baseline"]
    assert table["score"].tolist() == [1.0, 0.5]


def test_compare_models_reuses_folds_and_leaves_incomplete_candidates_unranked() -> None:
    class TrackingRegressor(DummyRegressor):
        folds: ClassVar[dict[float, list[tuple[int, ...]]]] = {}

        def __init__(self, *, constant: float, partial: bool = False):
            super().__init__(strategy="constant", constant=constant)
            self.fold_key = constant
            self.partial = partial

        def fit(self, X, y, sample_weight=None):
            self.folds.setdefault(self.fold_key, []).append(tuple(X.index))
            if self.partial and 0 not in X.index:
                raise ValueError("training rows missing")
            return super().fit(X, y, sample_weight=sample_weight)

    class UnclonableRegressor(DummyRegressor):
        def __sklearn_clone__(self):
            raise TypeError("estimator cannot be cloned")

    data = Dataset(pd.DataFrame({"x": range(6), "target": range(6)}))
    ports = tuple(
        InputBinding(block=name, port="model")
        for name in ("unclonable", "closer", "farther", "partial")
    )
    logs: list[str] = []
    output = run_compare_models(
        config={
            "target": "target",
            "mode": "cross_validation",
            "cv": 3,
            "metric": "mean_absolute_error",
        },
        inputs={
            "data": data,
            "models": [
                Model(UnclonableRegressor()),
                Model(TrackingRegressor(constant=2)),
                Model(TrackingRegressor(constant=8)),
                Model(TrackingRegressor(constant=3, partial=True)),
            ],
        },
        context=BlockContext(run_id="compare", repeatable_inputs={"models": ports}),
        log=logs.append,
    )
    table = output["table"].frame
    assert table["candidate"].tolist() == [
        "closer.model",
        "farther.model",
        "partial.model",
        "unclonable.model",
    ]
    assert table["rank"].iloc[:2].tolist() == [1, 2]
    assert table["score"].iloc[:2].tolist() == pytest.approx([1.5, 5.5])
    assert table.iloc[2:][["rank", "score"]].isna().all().all()
    assert table["successful_folds"].tolist() == [3, 3, 2, 0]
    assert table["failed_folds"].tolist() == [0, 0, 1, 3]
    assert TrackingRegressor.folds[2] == TrackingRegressor.folds[8] == TrackingRegressor.folds[3]
    assert any("partial.model: Fold 1 failed during fit" in line for line in logs)
    assert (
        "unclonable.model: Fold 1 failed during cloning: "
        "TypeError: estimator cannot be cloned" in logs
    )
