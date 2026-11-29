"""Tests for loading persisted artifacts as block inputs (#46)."""

from __future__ import annotations

import pickle
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from sklearn.decomposition import PCA
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

from operad_studio.artifacts.errors import ArtifactNotFoundError
from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.artifacts import run_artifact_load, run_model_load
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.registry import builtin_registry, builtin_runner_registry
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_dataset
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.manager import PipelineManager
from operad_studio.pipelines.models import BlockInstance, Link, PipelineDefinition, PortRef


@pytest.fixture
def store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(root=tmp_path / "artifacts")


@pytest.fixture
def context(store: ArtifactStore) -> BlockContext:
    return BlockContext(run_id="run-2", block_id="loader", artifacts=store)


def test_context_get_artifact_metadata(store: ArtifactStore, context: BlockContext) -> None:
    ref = store.write(b"payload", kind="sklearn.model", block="model.train", run="run-1")
    meta = context.get_artifact_metadata(ref)
    assert meta.id == ref.id
    assert meta.kind == "sklearn.model"
    assert meta.run == "run-1"


def test_context_get_artifact_metadata_requires_store() -> None:
    bare = BlockContext(run_id="run-1")
    with pytest.raises(RuntimeError, match="no artifact store"):
        bare.get_artifact_metadata("0" * 32)


def test_artifact_blocks_are_registered() -> None:
    registry = builtin_registry()
    runner_registry = builtin_runner_registry()

    load_def = registry.get("artifact.load")
    assert load_def.inputs == ()
    assert [p.name for p in load_def.outputs] == ["artifact"]
    assert load_def.outputs[0].data_type == ARTIFACT

    model_def = registry.get("model.load")
    assert [p.name for p in model_def.inputs] == ["artifact"]
    assert model_def.inputs[0].data_type == ARTIFACT
    assert [p.name for p in model_def.outputs] == ["model"]
    assert model_def.outputs[0].data_type == MODEL

    assert runner_registry.accepts_context("artifact.load")
    assert runner_registry.accepts_log("artifact.load")
    assert runner_registry.accepts_context("model.load")
    assert runner_registry.accepts_log("model.load")


def test_artifact_load_returns_ref_and_checks_kind(
    store: ArtifactStore, context: BlockContext
) -> None:
    ref = store.write(b"bytes", kind="sklearn.model", block="trainer", run="run-1")
    logs: list[str] = []

    out = run_artifact_load(
        config={"artifact_id": ref.id, "expected_kind": "sklearn.model"},
        inputs={},
        context=context,
        log=logs.append,
    )
    assert out["artifact"] == ref
    assert logs and "resolved artifact" in logs[0]
    assert ref.id in logs[0]

    with pytest.raises(ValueError, match="expected artifact kind"):
        run_artifact_load(
            config={"artifact_id": ref.id, "expected_kind": "image/png"},
            inputs={},
            context=context,
            log=lambda _: None,
        )

    with pytest.raises(ArtifactNotFoundError):
        run_artifact_load(
            config={"artifact_id": "0" * 32},
            inputs={},
            context=context,
            log=lambda _: None,
        )

    with pytest.raises(ValueError, match="artifact_id cannot be blank"):
        run_artifact_load(
            config={"artifact_id": "   "},
            inputs={},
            context=context,
            log=lambda _: None,
        )


def test_model_load_rehydrates_estimator_and_transformer(
    store: ArtifactStore, context: BlockContext
) -> None:
    estimator = LinearRegression().fit(np.array([[1.0], [2.0], [3.0]]), np.array([2.0, 4.0, 6.0]))
    model_ref = store.write(
        pickle.dumps(estimator), kind="sklearn.model", block="model.train", run="run-1"
    )
    logs: list[str] = []
    out = run_model_load(
        config={},
        inputs={"artifact": model_ref},
        context=context,
        log=logs.append,
    )
    loaded = out["model"]
    assert isinstance(loaded, Model)
    assert loaded.artifact == model_ref
    assert loaded.estimator.predict(np.array([[4.0]]))[0] == pytest.approx(8.0)
    assert logs and "LinearRegression" in logs[0]

    scaler = StandardScaler().fit(pd.DataFrame({"a": [0.0, 10.0]}))
    scaler_ref = store.write(
        pickle.dumps(scaler), kind="sklearn.transformer", block="scaler", run="run-1"
    )
    out_scaler = run_model_load(
        config={"expected_kind": "sklearn.transformer"},
        inputs={"artifact": scaler_ref},
        context=context,
        log=lambda _: None,
    )
    assert isinstance(out_scaler["model"], Model)
    transformed = out_scaler["model"].estimator.transform(pd.DataFrame({"a": [5.0]}))
    assert transformed[0, 0] == pytest.approx(0.0)


def test_model_load_rejects_non_estimator_object(
    store: ArtifactStore, context: BlockContext
) -> None:
    # A pickled object that does not implement predict or transform
    bad_obj = {"not": "an estimator"}
    ref = store.write(pickle.dumps(bad_obj), kind="sklearn.model", block="model.train", run="run-1")
    with pytest.raises(TypeError, match="is not an estimator or transformer"):
        run_model_load(
            config={"expected_kind": "sklearn.model"},
            inputs={"artifact": ref},
            context=context,
            log=lambda _: None,
        )


def test_model_load_rejects_wrong_kind_and_non_artifact(
    store: ArtifactStore, context: BlockContext
) -> None:
    ref = store.write(b"not-a-model", kind="plot", block="viz", run="run-1")
    with pytest.raises(ValueError, match="expected artifact kind"):
        run_model_load(
            config={"expected_kind": "sklearn.model"},
            inputs={"artifact": ref},
            context=context,
            log=lambda _: None,
        )

    with pytest.raises(TypeError, match="expected an ArtifactRef"):
        run_model_load(
            config={},
            inputs={"artifact": "not-an-artifact-ref"},
            context=context,
            log=lambda _: None,
        )


@pytest.mark.parametrize("block_id", ["model.predict", "model.transform"])
def test_pipeline_reuses_persisted_artifact_across_runs(
    store: ArtifactStore, block_id: str
) -> None:
    training = pd.DataFrame({"x": [1.0, 2.0, 3.0]})
    data = pd.DataFrame({"x": [4.0], "label": ["keep"]})
    if block_id == "model.predict":
        estimator = LinearRegression().fit(training, [3.0, 5.0, 7.0])
        expected = data.assign(prediction=[9.0])
    else:
        estimator = PCA(n_components=1).fit(training)
        expected = data.drop(columns="x").assign(pca0=[2.0])
    saved_ref: ArtifactRef = store.write(
        pickle.dumps(estimator), kind="sklearn.model", block="model.train", run="earlier-run"
    )

    definitions = builtin_registry()
    runners = builtin_runner_registry()
    definitions.register(
        BlockDefinition(
            id="test.data",
            name="Data",
            version="0.1.0",
            outputs=(Port(name="data", data_type=DATASET),),
        )
    )

    def provide_data(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"data": Dataset(data)}

    runners.register("test.data", provide_data)

    pipeline_def = PipelineDefinition(
        name="reuse-model",
        blocks=(
            BlockInstance(
                id="load_art",
                block="artifact.load",
                config={"artifact_id": saved_ref.id, "expected_kind": "sklearn.model"},
            ),
            BlockInstance(
                id="load_mod",
                block="model.load",
                config={"expected_kind": "sklearn.model"},
            ),
            BlockInstance(id="data", block="test.data"),
            BlockInstance(id="apply", block=block_id),
        ),
        links=(
            Link(
                source=PortRef(block="load_art", port="artifact"),
                target=PortRef(block="load_mod", port="artifact"),
            ),
            Link(
                source=PortRef(block="load_mod", port="model"),
                target=PortRef(block="apply", port="model"),
            ),
            Link(
                source=PortRef(block="data", port="data"),
                target=PortRef(block="apply", port="data"),
            ),
        ),
    )

    wired = PipelineManager(definitions).parse(pipeline_def.model_dump())
    executor = PipelineExecutor(runners)
    result = executor.run(wired, context=BlockContext(run_id="run-reuse", artifacts=store))

    assert result.status.value == "succeeded"
    outputs = {step.block: step.outputs for step in result.results}
    loaded = outputs["load_mod"]["model"]
    assert isinstance(loaded, Model)
    assert loaded.artifact == saved_ref
    pd.testing.assert_frame_equal(as_dataset(outputs["apply"]["data"]).frame, expected)
