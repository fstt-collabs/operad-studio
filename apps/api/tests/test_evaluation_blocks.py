"""Unit tests for model evaluation and metrics blocks."""

from __future__ import annotations

from typing import ClassVar

import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import make_classification, make_regression
from sklearn.dummy import DummyRegressor
from sklearn.exceptions import UndefinedMetricWarning
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from operad_studio.blocks import builtin_registry
from operad_studio.blocks.evaluation import (
    run_classification_metrics,
    run_cross_validate,
    run_regression_metrics,
)
from operad_studio.blocks.values import Dataset, Metrics, Model
from operad_studio.pipelines import PipelineManager


@pytest.fixture
def classification_data() -> Dataset:
    X, y = make_classification(
        n_samples=100,
        n_features=4,
        n_informative=3,
        n_redundant=0,
        n_classes=2,
        random_state=42,
    )
    df = pd.DataFrame(X, columns=["f1", "f2", "f3", "f4"])
    df["target"] = y
    return Dataset(frame=df)


@pytest.fixture
def multiclass_data() -> Dataset:
    X, y = make_classification(
        n_samples=120,
        n_features=4,
        n_informative=4,
        n_redundant=0,
        n_classes=3,
        n_clusters_per_class=1,
        random_state=42,
    )
    df = pd.DataFrame(X, columns=["f1", "f2", "f3", "f4"])
    df["target"] = y
    return Dataset(frame=df)


@pytest.fixture
def regression_data() -> Dataset:
    X, y, *_ = make_regression(
        n_samples=100,
        n_features=4,
        noise=0.1,
        random_state=42,
    )
    df = pd.DataFrame(X, columns=["f1", "f2", "f3", "f4"])
    # Shift target away from zero for MAPE testing
    df["target"] = y + 50.0
    return Dataset(frame=df)


def test_classification_metrics_binary(classification_data: Dataset) -> None:
    clf = LogisticRegression()
    df = classification_data.frame
    clf.fit(df.drop(columns=["target"]), df["target"])
    model = Model(estimator=clf)

    logs: list[str] = []
    result = run_classification_metrics(
        config={"target": "target", "average": "macro", "roc_auc": True},
        inputs={"model": model, "data": classification_data},
        log=logs.append,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert "accuracy" in metrics.values
    assert "precision" in metrics.values
    assert "recall" in metrics.values
    assert "f1" in metrics.values
    assert "roc_auc" in metrics.values
    assert metrics.values["accuracy"] is not None and metrics.values["accuracy"] > 0.8
    assert metrics.values["roc_auc"] is not None and metrics.values["roc_auc"] > 0.8
    assert len(logs) >= 2


def test_classification_metrics_multiclass(multiclass_data: Dataset) -> None:
    clf = LogisticRegression(max_iter=200)
    df = multiclass_data.frame
    clf.fit(df.drop(columns=["target"]), df["target"])
    model = Model(estimator=clf)

    result = run_classification_metrics(
        config={"target": "target", "average": "weighted", "roc_auc": True},
        inputs={"model": model, "data": multiclass_data},
        log=lambda _: None,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert metrics.values["accuracy"] is not None
    assert metrics.values["roc_auc"] is not None


def test_classification_metrics_no_predict_proba(classification_data: Dataset) -> None:
    class DummyNoProba:
        def predict(self, X: pd.DataFrame) -> list[int]:
            return [0] * len(X)

    model = Model(estimator=DummyNoProba())
    logs: list[str] = []
    result = run_classification_metrics(
        config={"target": "target", "roc_auc": True},
        inputs={"model": model, "data": classification_data},
        log=logs.append,
    )
    metrics = result["metrics"]
    assert metrics.values["roc_auc"] is None
    assert any("skipping ROC-AUC" in log for log in logs)


def test_classification_metrics_missing_target(classification_data: Dataset) -> None:
    clf = DecisionTreeClassifier().fit(
        classification_data.frame.drop(columns=["target"]),
        classification_data.frame["target"],
    )
    with pytest.raises(ValueError, match="target column 'wrong_target' not found"):
        run_classification_metrics(
            config={"target": "wrong_target"},
            inputs={"model": Model(estimator=clf), "data": classification_data},
            log=lambda _: None,
        )


def test_classification_metrics_wrong_model_type(classification_data: Dataset) -> None:
    with pytest.raises(TypeError, match="expected a Model"):
        run_classification_metrics(
            config={"target": "target"},
            inputs={"model": "not_a_model", "data": classification_data},
            log=lambda _: None,
        )


def test_regression_and_cv_wrong_model_type(
    regression_data: Dataset, classification_data: Dataset
) -> None:
    with pytest.raises(TypeError, match="expected a Model"):
        run_regression_metrics(
            config={"target": "target"},
            inputs={"model": 123, "data": regression_data},
            log=lambda _: None,
        )
    with pytest.raises(TypeError, match="expected a Model"):
        run_cross_validate(
            config={"target": "target"},
            inputs={"model": None, "data": classification_data},
            log=lambda _: None,
        )


def test_regression_metrics(regression_data: Dataset) -> None:
    reg = LinearRegression()
    df = regression_data.frame
    reg.fit(df.drop(columns=["target"]), df["target"])
    model = Model(estimator=reg)

    logs: list[str] = []
    result = run_regression_metrics(
        config={"target": "target", "mape": True},
        inputs={"model": model, "data": regression_data},
        log=logs.append,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert "mae" in metrics.values
    assert "mse" in metrics.values
    assert "rmse" in metrics.values
    assert "r2" in metrics.values
    assert "mape" in metrics.values
    assert metrics.values["r2"] is not None and metrics.values["r2"] > 0.95
    assert metrics.values["mape"] is not None


def test_regression_metrics_mape_with_zero() -> None:
    df = pd.DataFrame({"x": [1, 2, 3], "target": [0.0, 1.0, 2.0]})
    reg = LinearRegression().fit(df[["x"]], df["target"])
    logs: list[str] = []
    result = run_regression_metrics(
        config={"target": "target", "mape": True},
        inputs={"model": Model(estimator=reg), "data": Dataset(frame=df)},
        log=logs.append,
    )
    metrics = result["metrics"]
    assert metrics.values["mape"] is None
    assert any("MAPE is undefined" in log for log in logs)


def test_cross_validate_classification(classification_data: Dataset) -> None:
    clf = LogisticRegression()
    model = Model(estimator=clf)

    logs: list[str] = []
    result = run_cross_validate(
        config={"target": "target", "cv": 3, "scoring": "accuracy"},
        inputs={"model": model, "data": classification_data},
        log=logs.append,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert "accuracy_mean" in metrics.values
    assert "accuracy_std" in metrics.values
    assert metrics.values["accuracy_mean"] is not None and metrics.values["accuracy_mean"] > 0.7
    assert metrics.values["successful_folds"] == 3
    assert metrics.values["failed_folds"] == 0
    assert any("running 3-fold cross-validation" in log for log in logs)


def test_cross_validate_regression(regression_data: Dataset) -> None:
    reg = LinearRegression()
    model = Model(estimator=reg)

    result = run_cross_validate(
        config={"target": "target", "cv": 4, "scoring": "r2"},
        inputs={"model": model, "data": regression_data},
        log=lambda _: None,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert "r2_mean" in metrics.values
    assert "r2_std" in metrics.values
    assert metrics.values["r2_mean"] is not None and metrics.values["r2_mean"] > 0.9


def test_evaluation_rejects_empty_dataset() -> None:
    empty = Dataset(frame=pd.DataFrame({"x": [], "target": []}))
    clf = LogisticRegression()
    with pytest.raises(ValueError, match="empty dataset"):
        run_classification_metrics(
            config={"target": "target"},
            inputs={"model": Model(estimator=clf), "data": empty},
            log=lambda _: None,
        )
    with pytest.raises(ValueError, match="empty dataset"):
        run_regression_metrics(
            config={"target": "target"},
            inputs={"model": Model(estimator=LinearRegression()), "data": empty},
            log=lambda _: None,
        )
    with pytest.raises(ValueError, match="empty dataset"):
        run_cross_validate(
            config={"target": "target"},
            inputs={"model": Model(estimator=clf), "data": empty},
            log=lambda _: None,
        )


def test_evaluation_feature_subset_and_validation() -> None:
    df = pd.DataFrame(
        {
            "x1": [1.0, 2.0, 3.0, 4.0, 5.0],
            "extra": [99.0, 88.0, 77.0, 66.0, 55.0],
            "target": [2.0, 4.0, 6.0, 8.0, 10.0],
        }
    )
    reg = LinearRegression().fit(df[["x1"]], df["target"])
    result = run_regression_metrics(
        config={"target": "target", "features": ["x1"]},
        inputs={"model": Model(estimator=reg), "data": Dataset(frame=df)},
        log=lambda _: None,
    )
    assert result["metrics"].values["r2"] == pytest.approx(1.0)

    with pytest.raises(ValueError, match="duplicate column names"):
        run_regression_metrics(
            config={"target": "target", "features": ["x1", "x1"]},
            inputs={"model": Model(estimator=reg), "data": Dataset(frame=df)},
            log=lambda _: None,
        )

    with pytest.raises(ValueError, match="cannot also be a feature"):
        run_regression_metrics(
            config={"target": "target", "features": ["x1", "target"]},
            inputs={"model": Model(estimator=reg), "data": Dataset(frame=df)},
            log=lambda _: None,
        )

    with pytest.raises(ValueError, match="missing feature columns: nope"):
        run_regression_metrics(
            config={"target": "target", "features": ["nope"]},
            inputs={"model": Model(estimator=reg), "data": Dataset(frame=df)},
            log=lambda _: None,
        )


def test_cross_validate_with_feature_subset(classification_data: Dataset) -> None:
    clf = LogisticRegression()
    result = run_cross_validate(
        config={"target": "target", "features": ["f1", "f2"], "cv": 3, "scoring": "accuracy"},
        inputs={"model": Model(estimator=clf), "data": classification_data},
        log=lambda _: None,
    )
    metrics = result["metrics"]
    assert "accuracy_mean" in metrics.values
    assert "accuracy_std" in metrics.values
    assert metrics.values["accuracy_mean"] is not None and metrics.values["accuracy_mean"] > 0.5


@pytest.mark.parametrize(
    ("metric", "expected_mean", "expected_std"),
    [("mean_squared_error", 21.0, 16.0), ("mean_absolute_error", 4.0, 2.0)],
)
def test_cross_validate_reports_losses_with_positive_sign(
    metric: str, expected_mean: float, expected_std: float
) -> None:
    data = Dataset(pd.DataFrame({"x": [0, 1, 2, 3], "target": [1, 3, 5, 7]}))
    logs: list[str] = []
    result = run_cross_validate(
        config={"target": "target", "cv": 2, "scoring": f"neg_{metric}"},
        inputs={"model": Model(DummyRegressor(strategy="constant", constant=0)), "data": data},
        log=logs.append,
    )
    metrics = result["metrics"]
    assert metrics.values == {
        f"{metric}_mean": expected_mean,
        f"{metric}_std": expected_std,
        "successful_folds": 2,
        "failed_folds": 0,
    }
    assert f"{metric}: mean={expected_mean:.4f} std={expected_std:.4f}" in logs


def test_cross_validate_omits_undefined_fold_scores_from_the_summary() -> None:
    data = Dataset(pd.DataFrame({"x": [0, 1, 2, 3], "target": [0, 2, 4, 6]}))
    logs: list[str] = []
    estimator = LinearRegression()
    with pytest.warns(UndefinedMetricWarning):
        result = run_cross_validate(
            config={"target": "target", "cv": 3, "scoring": "r2"},
            inputs={"model": Model(estimator), "data": data},
            log=logs.append,
        )
    assert result["metrics"].values == {
        "r2_mean": 1.0,
        "r2_std": 0.0,
        "successful_folds": 1,
        "failed_folds": 2,
    }
    assert any("Fold 2 failed during scoring" in line and "non-finite" in line for line in logs)
    assert any("Fold 3 failed during scoring" in line and "non-finite" in line for line in logs)
    assert not hasattr(estimator, "coef_")


def test_cross_validate_reports_counts_when_all_fits_fail() -> None:
    data = Dataset(pd.DataFrame({"x": [0, 1, 2, 3, 4, 5], "target": [0] * 6}))
    logs: list[str] = []
    result = run_cross_validate(
        config={"target": "target", "cv": 3},
        inputs={"model": Model(LogisticRegression()), "data": data},
        log=logs.append,
    )
    assert result["metrics"].as_record()["values"] == {
        "accuracy_mean": None,
        "accuracy_std": None,
        "successful_folds": 0,
        "failed_folds": 3,
    }
    assert sum("failed during fit" in line for line in logs) == 3
    assert "accuracy: no valid fold scores" in logs


def test_cross_validate_rejects_impossible_split() -> None:
    data = Dataset(pd.DataFrame({"x": [0, 1], "target": [0, 1]}))
    with pytest.raises(ValueError, match="number of splits"):
        run_cross_validate(
            config={"target": "target", "cv": 3, "scoring": "r2"},
            inputs={"model": Model(LinearRegression()), "data": data},
            log=lambda _: None,
        )


def test_cross_validate_refits_preprocessing_on_training_rows_only() -> None:
    class TrackingScaler(StandardScaler):
        fit_rows: ClassVar[list[tuple[int, ...]]] = []

        def fit(self, X, y=None, sample_weight=None):
            assert list(X.columns) == ["x"]
            self.fit_rows.append(tuple(X.index))
            return super().fit(X, y, sample_weight=sample_weight)

    frame = pd.DataFrame({"raw": [1, 0, 2, 1, 2, 1], "x": [0, 1, 2, 3, 4, 100]})
    frame["target"] = 2 * frame["x"] + frame["raw"]
    scaler = TrackingScaler().fit(pd.DataFrame({"x": [1000, 2000]}, index=[10, 11]))
    result = run_cross_validate(
        config={"target": "target", "cv": 3, "scoring": "r2"},
        inputs={
            "model": Model(LinearRegression()),
            "data": Dataset(frame),
            "preprocessor": Model(scaler),
        },
        log=lambda _: None,
    )

    assert result["metrics"].values["r2_mean"] == pytest.approx(1.0)
    assert TrackingScaler.fit_rows == [(10, 11), (2, 3, 4, 5), (0, 1, 4, 5), (0, 1, 2, 3)]
    assert scaler.mean_ == pytest.approx([1500])


def test_cross_validate_rejects_preprocessor_fitted_on_wrong_feature_count() -> None:
    frame = pd.DataFrame({"x": [0, 1, 2], "y": [3, 4, 5], "z": [6, 7, 8], "target": [1, 2, 3]})
    scaler = StandardScaler().fit(np.zeros((3, 2)))
    with pytest.raises(ValueError, match="fitted on 2 features without column names"):
        run_cross_validate(
            config={"target": "target", "cv": 2, "scoring": "r2"},
            inputs={
                "model": Model(LinearRegression()),
                "data": Dataset(frame),
                "preprocessor": Model(scaler),
            },
            log=lambda _: None,
        )


def test_cross_validate_rejects_preprocessor_that_needs_the_target() -> None:
    frame = pd.DataFrame({"x": [0, 1, 2], "target": [1, 2, 3]})
    scaler = StandardScaler().fit(frame)
    with pytest.raises(
        ValueError, match="preprocessor columns missing from evaluation features: target"
    ):
        run_cross_validate(
            config={"target": "target", "cv": 2, "scoring": "r2"},
            inputs={
                "model": Model(LinearRegression()),
                "data": Dataset(frame),
                "preprocessor": Model(scaler),
            },
            log=lambda _: None,
        )


def test_evaluation_pipeline_wiring() -> None:
    manager = PipelineManager(builtin_registry())
    pipeline = manager.parse(
        {
            "name": "eval_test",
            "blocks": [
                {
                    "id": "src",
                    "block": "data.load_csv",
                    "config": {"file_id": "data-file"},
                },
                {
                    "id": "model_train",
                    "block": "model.train",
                    "config": {
                        "target": "target",
                        "model_type": "linear_regression",
                    },
                },
                {
                    "id": "eval_block",
                    "block": "eval.regression_metrics",
                    "config": {"target": "target"},
                },
            ],
            "links": [
                {
                    "source": {"block": "src", "port": "data"},
                    "target": {"block": "model_train", "port": "data"},
                },
                {
                    "source": {"block": "model_train", "port": "model"},
                    "target": {"block": "eval_block", "port": "model"},
                },
                {
                    "source": {"block": "src", "port": "data"},
                    "target": {"block": "eval_block", "port": "data"},
                },
            ],
        }
    )
    assert len(pipeline.steps) == 3
    assert [step.id for step in pipeline.steps] == ["src", "model_train", "eval_block"]


def test_regression_metrics_single_row_reports_r2_none() -> None:
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0], "target": [2.0, 4.0, 6.0]})
    reg = LinearRegression().fit(df[["x"]], df["target"])

    result = run_regression_metrics(
        config={"target": "target"},
        inputs={"model": Model(estimator=reg), "data": Dataset(frame=df.iloc[[0]])},
        log=lambda _: None,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert metrics.values["r2"] is None
    assert metrics.values["rmse"] is not None


def test_classification_metrics_single_class_reports_roc_auc_none(
    classification_data: Dataset,
) -> None:
    df = classification_data.frame
    clf = LogisticRegression().fit(df.drop(columns=["target"]), df["target"])
    single = df.loc[df["target"] == 0]

    result = run_classification_metrics(
        config={"target": "target"},
        inputs={"model": Model(estimator=clf), "data": Dataset(frame=single)},
        log=lambda _: None,
    )

    metrics = result["metrics"]
    assert isinstance(metrics, Metrics)
    assert metrics.values["roc_auc"] is None
    assert metrics.values["accuracy"] is not None


def test_classification_metrics_rejects_unseen_labels(classification_data: Dataset) -> None:
    df = classification_data.frame
    clf = LogisticRegression().fit(df.drop(columns=["target"]), df["target"])
    shifted = df.head(4).copy()
    shifted["target"] = [0, 5, 1, 5]

    with pytest.raises(ValueError, match="not trained on"):
        run_classification_metrics(
            config={"target": "target"},
            inputs={"model": Model(estimator=clf), "data": Dataset(frame=shifted)},
            log=lambda _: None,
        )


def test_regression_metrics_does_not_mutate_the_dataset(regression_data: Dataset) -> None:
    frame: pd.DataFrame = regression_data.frame.copy()
    pipeline = Pipeline(
        [("scaler", StandardScaler(copy=False)), ("model", LinearRegression())]
    ).fit(frame.drop(columns=["target"]).copy(), frame["target"])
    before = frame.copy(deep=True)

    run_regression_metrics(
        config={"target": "target"},
        inputs={"model": Model(estimator=pipeline), "data": Dataset(frame=frame)},
        log=lambda _: None,
    )

    pd.testing.assert_frame_equal(frame, before)
