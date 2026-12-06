from collections.abc import Callable, Mapping
from typing import Any

import pytest

from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.blocks.registry import (
    BlockRegistry,
    BlockRunnerRegistry,
    DuplicateBlockError,
    DuplicateRunnerError,
    UnknownBlockError,
    UnknownRunnerError,
    builtin_registry,
    builtin_runner_registry,
)


def _definition(block_id: str) -> BlockDefinition:
    return BlockDefinition(id=block_id, name=block_id, version="1.0.0")


def test_register_get_and_list() -> None:
    registry = BlockRegistry()
    second = _definition("b")
    first = _definition("a")
    registry.register(second)
    registry.register(first)

    assert registry.get("a") == first
    assert [block.id for block in registry.list()] == ["a", "b"]
    assert "a" in registry
    assert "missing" not in registry
    assert len(registry) == 2


def test_duplicate_and_unknown_ids() -> None:
    registry = BlockRegistry()
    registry.register(_definition("a"))

    with pytest.raises(DuplicateBlockError, match="already registered"):
        registry.register(_definition("a"))
    with pytest.raises(UnknownBlockError, match="unknown block"):
        registry.get("missing")


def test_registries_are_isolated() -> None:
    first = BlockRegistry()
    second = BlockRegistry()
    first.register(_definition("a"))

    assert len(first) == 1
    assert len(second) == 0


def test_builtin_registry_is_populated() -> None:
    registry = builtin_registry()

    assert [block.id for block in registry.list()] == [
        "artifact.load",
        "data.cast_columns",
        "data.date_features",
        "data.drop_columns",
        "data.encode_categorical",
        "data.filter_rows",
        "data.group_by",
        "data.handle_missing",
        "data.join",
        "data.k_fold_split",
        "data.load_csv",
        "data.load_excel",
        "data.load_json",
        "data.rename_columns",
        "data.sample",
        "data.select_columns",
        "data.train_test_split",
        "deep_learning.cnn_train",
        "deep_learning.fit_vocabulary",
        "deep_learning.image_dataset",
        "deep_learning.load_checkpoint",
        "deep_learning.mlp_predict",
        "deep_learning.mlp_train",
        "deep_learning.text_dataset",
        "deep_learning.transformer_train",
        "eval.classification_metrics",
        "eval.compare_models",
        "eval.cross_validate",
        "eval.regression_metrics",
        "export.dataset",
        "export.file",
        "features.fit_scaler",
        "features.scale",
        "model.agglomerative_clustering",
        "model.dbscan",
        "model.decision_tree",
        "model.gaussian_mixture",
        "model.gradient_boosting",
        "model.kmeans",
        "model.knn",
        "model.linear_regression",
        "model.load",
        "model.logistic_regression",
        "model.pca",
        "model.predict",
        "model.predict_proba",
        "model.random_forest",
        "model.svm",
        "model.train",
        "model.transform",
        "model.truncated_svd",
        "sink",
        "source",
        "test.collect_numbers",
        "test.number",
        "test.sleep",
        "transform",
        "viz.bar",
        "viz.box",
        "viz.confusion_matrix",
        "viz.correlation_heatmap",
        "viz.feature_importance",
        "viz.histogram",
        "viz.line",
        "viz.precision_recall_curve",
        "viz.residual_plot",
        "viz.roc_curve",
        "viz.scatter",
    ]
    assert registry.get("source").name == "Source"


def test_runner_registry_register_get_and_errors() -> None:
    def runner(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {}

    registry = BlockRunnerRegistry()
    registry.register("source", runner)

    assert registry.get("source") is runner
    assert "source" in registry
    assert "sink" not in registry
    assert len(registry) == 1
    with pytest.raises(DuplicateRunnerError, match="already registered"):
        registry.register("source", runner)
    with pytest.raises(UnknownRunnerError, match="no runner registered"):
        registry.get("sink")


def test_builtin_runner_registry_is_populated() -> None:
    registry = builtin_runner_registry()

    assert all(
        block_id in registry
        for block_id in (
            "source",
            "transform",
            "sink",
            "artifact.load",
            "data.load_csv",
            "data.load_json",
            "data.load_excel",
            "data.train_test_split",
            "data.select_columns",
            "data.rename_columns",
            "data.drop_columns",
            "data.filter_rows",
            "data.handle_missing",
            "data.cast_columns",
            "data.encode_categorical",
            "data.date_features",
            "data.k_fold_split",
            "data.sample",
            "data.join",
            "data.group_by",
            "export.dataset",
            "features.fit_scaler",
            "features.scale",
            "model.load",
            "model.train",
            "export.file",
            "deep_learning.mlp_train",
            "deep_learning.mlp_predict",
            "deep_learning.cnn_train",
            "deep_learning.image_dataset",
            "deep_learning.fit_vocabulary",
            "deep_learning.text_dataset",
            "deep_learning.transformer_train",
            "deep_learning.load_checkpoint",
            "viz.confusion_matrix",
            "viz.feature_importance",
            "viz.precision_recall_curve",
            "viz.residual_plot",
            "viz.roc_curve",
            "viz.scatter",
            "viz.histogram",
            "viz.box",
            "viz.bar",
            "viz.line",
            "viz.correlation_heatmap",
            "eval.classification_metrics",
            "eval.compare_models",
            "eval.regression_metrics",
            "eval.cross_validate",
            "model.linear_regression",
            "model.logistic_regression",
            "model.decision_tree",
            "model.random_forest",
            "model.gradient_boosting",
            "model.svm",
            "model.knn",
            "model.kmeans",
            "model.dbscan",
            "model.agglomerative_clustering",
            "model.gaussian_mixture",
            "model.pca",
            "model.truncated_svd",
            "model.predict",
            "model.predict_proba",
            "model.transform",
        )
    )
    assert len(registry) == 68
    assert all(
        block_id in registry
        for block_id in ("test.number", "test.sleep", "test.collect_numbers")
    )
    assert not any(registry.accepts_log(block_id) for block_id in ("source", "transform", "sink"))


def test_runner_registry_detects_opt_in_log_callback() -> None:
    def plain(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {}

    def logging(
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        log: Callable[[str], None],
    ) -> Mapping[str, Any]:
        log("hello")
        return {}

    registry = BlockRunnerRegistry()
    registry.register("plain", plain)
    registry.register("logging", logging)

    assert not registry.accepts_log("plain")
    assert registry.accepts_log("logging")
    assert registry.get("logging") is logging


def test_positional_only_log_parameter_is_rejected() -> None:
    def runner(
        log: str = "unused", /, *, config: Mapping[str, Any], inputs: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        return {}

    with pytest.raises(ValueError, match="passable by keyword"):
        BlockRunnerRegistry().register("bad", runner)


def test_positional_only_context_parameter_is_rejected() -> None:
    def runner(
        context: str = "unused", /, *, config: Mapping[str, Any], inputs: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        return {}

    with pytest.raises(ValueError, match="passable by keyword"):
        BlockRunnerRegistry().register("bad", runner)
