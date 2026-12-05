"""Verify how Compare Models scores and ranks candidates."""

import pandas as pd
import pytest
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.tree import DecisionTreeClassifier

from operad_studio.blocks.comparison import CompareModelsConfig, compare_holdout
from operad_studio.blocks.values import Dataset, Model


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
