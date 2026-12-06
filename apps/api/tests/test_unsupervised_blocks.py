"""Tests for unsupervised model training blocks."""

from __future__ import annotations

import pickle
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from pydantic import ValidationError
from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
from sklearn.decomposition import PCA, TruncatedSVD
from sklearn.mixture import GaussianMixture

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ARTIFACT,
    DATASET,
    MODEL,
    BlockDefinition,
    Dataset,
    Model,
    Port,
    as_artifact,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.unsupervised import (
    UNSUPERVISED_BLOCKS,
    UNSUPERVISED_RUNNERS,
    AgglomerativeConfig,
    run_agglomerative_clustering,
    run_dbscan,
    run_gaussian_mixture,
    run_kmeans,
    run_pca,
    run_truncated_svd,
)
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus
from operad_studio.runs.recorder import RunRecorder

_NUMERIC_DATA = pd.DataFrame(
    {
        "x1": [0.0, 0.2, 0.4, 0.6, 10.0, 10.2, 10.4, 10.6],
        "x2": [0.0, 0.1, 0.3, 0.5, 10.0, 10.1, 10.3, 10.5],
        "x3": [1.0, 1.1, 1.2, 1.3, 2.0, 2.1, 2.2, 2.3],
        "label": ["a", "a", "a", "a", "b", "b", "b", "b"],
    }
)


def _context(tmp_path: Path, block_id: str = "unsup") -> BlockContext:
    return BlockContext(run_id="run-1", block_id=block_id, artifacts=ArtifactStore(tmp_path))


def test_unsupervised_block_definitions_and_registry() -> None:
    expected_ids = [
        "model.kmeans",
        "model.dbscan",
        "model.agglomerative_clustering",
        "model.gaussian_mixture",
        "model.pca",
        "model.truncated_svd",
    ]
    assert [block.id for block in UNSUPERVISED_BLOCKS] == expected_ids

    definitions = builtin_registry()
    runners = builtin_runner_registry()
    for block in UNSUPERVISED_BLOCKS:
        assert block.id in definitions
        assert block.id in runners
        assert block.name and block.version and block.description
        assert block.inputs == (Port(name="data", data_type=DATASET),)
        assert block.outputs == (
            Port(name="model", data_type=MODEL),
            Port(name="model_file", data_type=ARTIFACT),
        )
        assert "features" in block.config_schema["properties"]
        assert runners.accepts_context(block.id)
        assert runners.accepts_log(block.id)


@pytest.mark.parametrize(
    ("runner", "expected_cls", "config"),
    [
        (run_kmeans, KMeans, {"n_clusters": 2, "random_state": 0}),
        (run_dbscan, DBSCAN, {"eps": 1.0, "min_samples": 2}),
        (
            run_agglomerative_clustering,
            AgglomerativeClustering,
            {"n_clusters": 2, "linkage": "ward"},
        ),
        (run_gaussian_mixture, GaussianMixture, {"n_components": 2, "random_state": 0}),
        (run_pca, PCA, {"n_components": 2, "random_state": 0}),
        (run_truncated_svd, TruncatedSVD, {"n_components": 2, "random_state": 0}),
    ],
)
def test_unsupervised_estimators_fit_and_emit_artifacts(
    tmp_path: Path,
    runner: Any,
    expected_cls: type[Any],
    config: dict[str, Any],
) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="unsup", artifacts=store)
    logs: list[str] = []

    produced = runner(
        config=config,
        inputs={"data": Dataset(_NUMERIC_DATA)},
        context=context,
        log=logs.append,
    )

    model = produced["model"]
    ref = as_artifact(produced["model_file"])
    assert isinstance(model, Model) and model.artifact == ref
    assert isinstance(model.estimator, expected_cls)
    assert model.as_record()["estimator"] == expected_cls.__name__
    assert store.get_metadata(ref).kind == "sklearn.model"

    loaded = pickle.loads(store.read(ref))
    assert isinstance(loaded, expected_cls)
    assert logs == [f"fitted {expected_cls.__name__} on 8 rows (3 features) as {ref.id}"]


def test_pca_and_kmeans_transform_and_predict_after_unpickle(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="unsup", artifacts=store)

    pca_out = run_pca(
        config={"n_components": 2, "features": ["x1", "x2"]},
        inputs={"data": Dataset(_NUMERIC_DATA)},
        context=context,
        log=lambda _: None,
    )
    pca_est = pickle.loads(store.read(as_artifact(pca_out["model_file"])))
    transformed = pca_est.transform(pd.DataFrame({"x1": [0.1, 10.1], "x2": [0.1, 10.1]}))
    assert transformed.shape == (2, 2)

    km_out = run_kmeans(
        config={"n_clusters": 2, "features": ["x1", "x2"], "random_state": 0},
        inputs={"data": Dataset(_NUMERIC_DATA)},
        context=context,
        log=lambda _: None,
    )
    km_est = pickle.loads(store.read(as_artifact(km_out["model_file"])))
    labels = km_est.predict(pd.DataFrame({"x1": [0.1, 10.1], "x2": [0.1, 10.1]}))
    assert len(set(labels.tolist())) == 2


def test_unsupervised_validation_and_error_handling(tmp_path: Path) -> None:
    context = _context(tmp_path)
    logs: list[str] = []
    dataset = Dataset(_NUMERIC_DATA)

    with pytest.raises(TypeError, match="expected a Dataset"):
        run_kmeans(config={}, inputs={"data": {"x1": [1]}}, context=context, log=logs.append)

    with pytest.raises(ValueError, match="empty dataset"):
        run_kmeans(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"x1": []}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="missing columns: nope"):
        run_pca(
            config={"features": ["x1", "nope"]},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="duplicate column names"):
        run_pca(
            config={"features": ["x1", "x1"]},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="at least one feature column"):
        run_kmeans(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"label": ["a", "b"]}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValueError, match="missing values"):
        run_pca(
            config={},
            inputs={"data": Dataset(pd.DataFrame({"x1": [1.0, float("nan")]}))},
            context=context,
            log=logs.append,
        )

    with pytest.raises(ValidationError):
        run_kmeans(
            config={"n_clusters": 0},
            inputs={"data": dataset},
            context=context,
            log=logs.append,
        )


def test_unsupervised_pipeline_executes_end_to_end(tmp_path: Path) -> None:
    definitions = builtin_registry()
    runners = builtin_runner_registry()
    artifacts = ArtifactStore(tmp_path / "artifacts")

    def provide_data(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"data": Dataset(_NUMERIC_DATA)}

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
            "name": "unsupervised-flow",
            "blocks": [
                {"id": "src", "block": "test.provide"},
                {"id": "scale", "block": "features.scale", "config": {"columns": ["x1", "x2"]}},
                {
                    "id": "cluster",
                    "block": "model.kmeans",
                    "config": {"n_clusters": 2, "features": ["x1", "x2"], "random_state": 0},
                },
            ],
            "links": [
                {
                    "source": {"block": "src", "port": "data"},
                    "target": {"block": "scale", "port": "data"},
                },
                {
                    "source": {"block": "scale", "port": "data"},
                    "target": {"block": "cluster", "port": "data"},
                },
            ],
        }
    )

    recorder = RunRecorder()
    result = PipelineExecutor(runners).run(
        pipeline,
        recorder=recorder,
        context=BlockContext(run_id="run-unsup-e2e", artifacts=artifacts),
    )

    assert result.status is RunStatus.SUCCEEDED
    cluster_outputs = result.results[2].outputs
    assert isinstance(cluster_outputs["model"], Model)
    assert isinstance(cluster_outputs["model"].estimator, KMeans)
    ref = as_artifact(cluster_outputs["model_file"])
    assert artifacts.get_metadata(ref).block == "cluster"
    assert set(UNSUPERVISED_RUNNERS) == {block.id for block in UNSUPERVISED_BLOCKS}


def test_agglomerative_config_rejects_ward_with_non_euclidean_metric() -> None:
    with pytest.raises(ValidationError, match="ward"):
        AgglomerativeConfig.model_validate({"linkage": "ward", "metric": "cosine"})
