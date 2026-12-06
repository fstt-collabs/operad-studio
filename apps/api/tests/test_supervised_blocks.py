"""Tests for supervised model training blocks."""

from __future__ import annotations

import pickle
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from pydantic import ValidationError
from sklearn.ensemble import (
    GradientBoostingClassifier,
    GradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.svm import SVC, SVR
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ARTIFACT,
    DATASET,
    MODEL,
    Dataset,
    Model,
    Port,
    as_artifact,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.supervised import (
    SUPERVISED_BLOCKS,
    SUPERVISED_RUNNERS,
    RandomForestConfig,
    SvmConfig,
    run_decision_tree,
    run_gradient_boosting,
    run_knn,
    run_linear_regression,
    run_logistic_regression,
    run_random_forest,
    run_svm,
)
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus
from operad_studio.runs.recorder import RunRecorder

_REGRESSION_DATA = pd.DataFrame(
    {
        "x1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
        "x2": [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0],
        "y": [2.5, 5.0, 7.5, 10.0, 12.5, 15.0, 17.5, 20.0],
    }
)

_CLASSIFICATION_DATA = pd.DataFrame(
    {
        "x1": [0.0, 0.2, 0.4, 0.6, 5.0, 5.2, 5.4, 5.6],
        "x2": [1.0, 1.1, 0.9, 1.2, 6.0, 6.1, 5.9, 6.2],
        "label": [0, 0, 0, 0, 1, 1, 1, 1],
    }
)


def _context(tmp_path: Path, block_id: str = "train") -> BlockContext:
    return BlockContext(run_id="run-1", block_id=block_id, artifacts=ArtifactStore(tmp_path))


def test_supervised_block_definitions_and_registry() -> None:
    expected_ids = [
        "model.linear_regression",
        "model.logistic_regression",
        "model.decision_tree",
        "model.random_forest",
        "model.gradient_boosting",
        "model.svm",
        "model.knn",
    ]
    assert [block.id for block in SUPERVISED_BLOCKS] == expected_ids

    definitions = builtin_registry()
    runners = builtin_runner_registry()
    for block in SUPERVISED_BLOCKS:
        assert block.id in definitions
        assert block.id in runners
        assert block.name and block.version and block.description
        assert block.inputs == (Port(name="data", data_type=DATASET),)
        assert block.outputs == (
            Port(name="model", data_type=MODEL),
            Port(name="model_file", data_type=ARTIFACT),
        )
        assert "target" in block.config_schema["properties"]
        assert "features" in block.config_schema["properties"]
        assert runners.accepts_context(block.id)
        assert runners.accepts_log(block.id)


def test_linear_regression_fits_and_persists_artifact(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="lr", artifacts=store)
    logs: list[str] = []

    produced = run_linear_regression(
        config={"target": "y", "fit_intercept": True},
        inputs={"data": Dataset(_REGRESSION_DATA)},
        context=context,
        log=logs.append,
    )

    model = produced["model"]
    ref = as_artifact(produced["model_file"])
    assert isinstance(model, Model) and model.artifact == ref
    assert isinstance(model.estimator, LinearRegression)
    assert model.as_record()["estimator"] == "LinearRegression"
    assert store.get_metadata(ref).kind == "sklearn.model"

    loaded = pickle.loads(store.read(ref))
    assert loaded.predict(pd.DataFrame({"x1": [9.0], "x2": [4.5]}))[0] == pytest.approx(22.5)
    assert logs == [f"fitted LinearRegression on 8 rows (2 features) as {ref.id}"]


def test_logistic_regression_fits_and_persists_artifact(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="logreg", artifacts=store)
    logs: list[str] = []

    produced = run_logistic_regression(
        config={"target": "label", "C": 2.0, "max_iter": 200, "random_state": 42},
        inputs={"data": Dataset(_CLASSIFICATION_DATA)},
        context=context,
        log=logs.append,
    )

    model = produced["model"]
    ref = as_artifact(produced["model_file"])
    assert isinstance(model, Model) and model.artifact == ref
    assert isinstance(model.estimator, LogisticRegression)
    loaded = pickle.loads(store.read(ref))
    preds = loaded.predict(pd.DataFrame({"x1": [0.1, 5.5], "x2": [1.0, 6.0]}))
    assert preds.tolist() == [0, 1]
    assert logs == [f"fitted LogisticRegression on 8 rows (2 features) as {ref.id}"]


@pytest.mark.parametrize(
    ("runner", "task", "expected_cls", "extra_config"),
    [
        (
            run_decision_tree,
            "classification",
            DecisionTreeClassifier,
            {"max_depth": 3, "random_state": 0},
        ),
        (
            run_decision_tree,
            "regression",
            DecisionTreeRegressor,
            {"max_depth": 3, "random_state": 0},
        ),
        (
            run_random_forest,
            "classification",
            RandomForestClassifier,
            {"n_estimators": 10, "random_state": 0},
        ),
        (
            run_random_forest,
            "regression",
            RandomForestRegressor,
            {"n_estimators": 10, "random_state": 0},
        ),
        (
            run_gradient_boosting,
            "classification",
            GradientBoostingClassifier,
            {"n_estimators": 10, "learning_rate": 0.1, "random_state": 0},
        ),
        (
            run_gradient_boosting,
            "regression",
            GradientBoostingRegressor,
            {"n_estimators": 10, "learning_rate": 0.1, "random_state": 0},
        ),
        (run_svm, "classification", SVC, {"C": 1.0, "kernel": "linear", "random_state": 0}),
        (run_svm, "regression", SVR, {"C": 1.0, "kernel": "linear", "epsilon": 0.05}),
        (
            run_knn,
            "classification",
            KNeighborsClassifier,
            {"n_neighbors": 3, "weights": "distance"},
        ),
        (run_knn, "regression", KNeighborsRegressor, {"n_neighbors": 3, "weights": "uniform"}),
    ],
)
def test_dual_task_estimators_fit_and_predict(
    tmp_path: Path,
    runner: Any,
    task: str,
    expected_cls: type[Any],
    extra_config: dict[str, Any],
) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="train", artifacts=store)
    is_clf = task == "classification"
    frame = _CLASSIFICATION_DATA if is_clf else _REGRESSION_DATA
    target = "label" if is_clf else "y"
    logs: list[str] = []

    produced = runner(
        config={"target": target, "task": task, **extra_config},
        inputs={"data": Dataset(frame)},
        context=context,
        log=logs.append,
    )

    model = produced["model"]
    ref = as_artifact(produced["model_file"])
    assert isinstance(model, Model) and model.artifact == ref
    assert isinstance(model.estimator, expected_cls)
    assert store.get_metadata(ref).kind == "sklearn.model"

    loaded = pickle.loads(store.read(ref))
    sample = (
        pd.DataFrame({"x1": [0.1, 5.5], "x2": [1.0, 6.0]})
        if is_clf
        else pd.DataFrame({"x1": [2.0], "x2": [1.0]})
    )
    preds = loaded.predict(sample)
    assert len(preds) == len(sample)
    if is_clf:
        assert preds.tolist() == [0, 1]
    assert logs[0].startswith(f"fitted {expected_cls.__name__} on 8 rows (2 features) as {ref.id}")


def test_explicit_feature_subset_is_respected(tmp_path: Path) -> None:
    frame = pd.DataFrame(
        {
            "x1": [1.0, 2.0, 3.0, 4.0],
            "unused": [100.0, 200.0, 300.0, 400.0],
            "y": [2.0, 4.0, 6.0, 8.0],
        }
    )
    logs: list[str] = []
    produced = run_linear_regression(
        config={"target": "y", "features": ["x1"]},
        inputs={"data": Dataset(frame)},
        context=_context(tmp_path),
        log=logs.append,
    )

    estimator: Any = produced["model"].estimator
    assert isinstance(estimator, LinearRegression)
    feature_names: list[str] = list(estimator.feature_names_in_)  # type: ignore[union-attr]
    assert feature_names == ["x1"]
    assert estimator.predict(pd.DataFrame({"x1": [5.0]}))[0] == pytest.approx(10.0)
    assert "1 features" in logs[0]


def test_supervised_validation_and_error_handling(tmp_path: Path) -> None:
    context = _context(tmp_path)
    logs: list[str] = []
    dataset = Dataset(_REGRESSION_DATA)

    with pytest.raises(TypeError, match="expected a Dataset"):
        run_linear_regression(
            config={"target": "y"}, inputs={"data": {"x1": [1]}}, context=context, log=logs.append
        )

    with pytest.raises(ValueError, match="empty dataset"):
        run_linear_regression(
            config={"target": "y"},
            inputs={"data": Dataset(pd.DataFrame({"x1": [], "y": []}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="missing columns: nope"):
        run_linear_regression(
            config={"target": "nope"}, inputs={"data": dataset}, context=context, log=logs.append
        )

    with pytest.raises(ValueError, match="missing columns: nope"):
        run_linear_regression(
            config={"target": "y", "features": ["x1", "nope"]},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="duplicate column names"):
        run_linear_regression(
            config={"target": "y", "features": ["x1", "x1"]},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="cannot also be a feature"):
        run_linear_regression(
            config={"target": "y", "features": ["x1", "y"]},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="at least one feature column"):
        run_linear_regression(
            config={"target": "y"},
            inputs={"data": Dataset(pd.DataFrame({"y": [1.0, 2.0]}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="missing values"):
        run_linear_regression(
            config={"target": "y"},
            inputs={"data": Dataset(pd.DataFrame({"x1": [1.0, 2.0], "y": [1.0, float("nan")]}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValidationError):
        run_random_forest(
            config={"target": "y", "n_estimators": 0},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )


def test_supervised_pipeline_executes_end_to_end(tmp_path: Path) -> None:
    definitions = builtin_registry()
    runners = builtin_runner_registry()
    artifacts = ArtifactStore(tmp_path / "artifacts")

    def provide_data(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"data": Dataset(_CLASSIFICATION_DATA)}

    from operad_studio.blocks import BlockDefinition

    definitions.register(
        BlockDefinition(
            id="test.provide",
            name="Provide",
            version="0.1.0",
            outputs=(Port(name="data", data_type=DATASET),),
        )
    )
    runners.register("test.provide", provide_data)

    pipeline = PipelineManager(definitions).parse(
        {
            "name": "supervised-flow",
            "blocks": [
                {"id": "src", "block": "test.provide"},
                {"id": "scale", "block": "features.scale", "config": {"columns": ["x1", "x2"]}},
                {
                    "id": "fit",
                    "block": "model.random_forest",
                    "config": {
                        "target": "label",
                        "task": "classification",
                        "n_estimators": 10,
                        "random_state": 0,
                    },
                },
                {"id": "predict", "block": "model.predict"},
                {"id": "probabilities", "block": "model.predict_proba"},
            ],
            "links": [
                {
                    "source": {"block": "src", "port": "data"},
                    "target": {"block": "scale", "port": "data"},
                },
                {
                    "source": {"block": "scale", "port": "data"},
                    "target": {"block": "fit", "port": "data"},
                },
                {
                    "source": {"block": "fit", "port": "model"},
                    "target": {"block": "predict", "port": "model"},
                },
                {
                    "source": {"block": "scale", "port": "data"},
                    "target": {"block": "predict", "port": "data"},
                },
                {
                    "source": {"block": "fit", "port": "model"},
                    "target": {"block": "probabilities", "port": "model"},
                },
                {
                    "source": {"block": "predict", "port": "data"},
                    "target": {"block": "probabilities", "port": "data"},
                },
            ],
        }
    )

    recorder = RunRecorder()
    result = PipelineExecutor(runners).run(
        pipeline,
        recorder=recorder,
        context=BlockContext(run_id="run-e2e", artifacts=artifacts),
    )

    assert result.status is RunStatus.SUCCEEDED
    fit_outputs = result.results[2].outputs
    assert isinstance(fit_outputs["model"], Model)
    assert isinstance(fit_outputs["model"].estimator, RandomForestClassifier)
    ref = as_artifact(fit_outputs["model_file"])
    assert artifacts.get_metadata(ref).block == "fit"
    predictions = result.results[3].outputs["data"]
    assert isinstance(predictions, Dataset)
    assert (
        predictions.frame["prediction"].tolist()
        == fit_outputs["model"].estimator.predict(predictions.frame[["x1", "x2"]]).tolist()
    )
    probabilities = result.results[4].outputs["data"]
    assert isinstance(probabilities, Dataset)
    classifier = fit_outputs["model"].estimator
    probability_columns = [f"probability_{label}" for label in classifier.classes_]
    assert list(probabilities.frame.columns) == [*predictions.frame.columns, *probability_columns]
    assert probabilities.frame[probability_columns].to_numpy() == pytest.approx(
        classifier.predict_proba(predictions.frame[["x1", "x2"]])
    )
    assert set(SUPERVISED_RUNNERS) == {block.id for block in SUPERVISED_BLOCKS}


def test_knn_rejects_neighbors_beyond_the_training_rows(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="n_neighbors"):
        run_knn(
            config={"target": "y", "n_neighbors": 10},
            inputs={"data": Dataset(_REGRESSION_DATA.head(3))},
            context=_context(tmp_path),
            log=lambda _: None,
        )


def test_supervised_config_rejects_invalid_gamma_and_seed() -> None:
    with pytest.raises(ValidationError):
        SvmConfig.model_validate({"target": "y", "gamma": -1.0})
    with pytest.raises(ValidationError):
        RandomForestConfig.model_validate({"target": "y", "random_state": -1})
