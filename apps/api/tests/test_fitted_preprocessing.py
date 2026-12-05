"""Verify that fitted preprocessing can be wired and reloaded for new data."""

from pathlib import Path

import pandas as pd
import pytest

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.artifacts import run_model_load
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, Port
from operad_studio.blocks.fitted_preprocessing import run_fit_scaler
from operad_studio.blocks.inference import run_transform
from operad_studio.blocks.registry import builtin_registry, builtin_runner_registry
from operad_studio.blocks.types import DATASET
from operad_studio.blocks.values import Dataset
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.manager import PipelineManager


def test_duplicate_scaler_columns_are_reported_on_the_settings_field() -> None:
    report = PipelineManager(builtin_registry()).validate(
        {
            "name": "Duplicate features",
            "blocks": [
                {
                    "id": "fit",
                    "block": "features.fit_scaler",
                    "config": {"columns": ["x", "x"]},
                }
            ],
        }
    )
    assert any(
        issue.block == "fit"
        and issue.field_path == ("columns",)
        and "duplicate feature names" in issue.message
        for issue in report.issues
    )


def test_fit_scaler_rejects_non_numeric_column() -> None:
    data = Dataset(pd.DataFrame({"x": ["a", "b"], "target": [0, 1]}))
    with pytest.raises(ValueError, match="Fit Scaler requires numeric column 'x'"):
        run_fit_scaler(
            config={"columns": ["x"]},
            inputs={"data": data},
            context=BlockContext(run_id="train"),
            log=lambda _: None,
        )


def test_fit_scaler_reuses_training_state_on_validation_and_inference(tmp_path: Path) -> None:
    training = pd.DataFrame({"x": [0, 4], "y": [10, 30], "target": [0, 1]}, index=[2, 9])
    validation = pd.DataFrame({"target": [1], "y": [50], "x": [8]}, index=[13])
    blocks = builtin_registry()
    runners = builtin_runner_registry()
    blocks.register(
        BlockDefinition(
            id="test.datasets",
            name="Test data",
            version="1",
            outputs=(
                Port(name="train", data_type=DATASET),
                Port(name="validation", data_type=DATASET),
            ),
        )
    )
    runners.register(
        "test.datasets",
        lambda **_: {"train": Dataset(training), "validation": Dataset(validation)},
    )
    pipeline = PipelineManager(blocks).parse(
        {
            "name": "Scale train and validation",
            "blocks": [
                {"id": "datasets", "block": "test.datasets"},
                {"id": "fit", "block": "features.fit_scaler", "config": {"columns": ["x", "y"]}},
                {"id": "apply", "block": "model.transform"},
            ],
            "links": [
                {
                    "source": {"block": "datasets", "port": "train"},
                    "target": {"block": "fit", "port": "data"},
                },
                {
                    "source": {"block": "datasets", "port": "validation"},
                    "target": {"block": "apply", "port": "data"},
                },
                {
                    "source": {"block": "fit", "port": "model"},
                    "target": {"block": "apply", "port": "model"},
                },
            ],
        }
    )
    store = ArtifactStore(root=tmp_path / "artifacts")
    executor = PipelineExecutor(runners)
    try:
        result = executor.run(pipeline, context=BlockContext(run_id="train", artifacts=store))
    finally:
        executor.close()

    assert result.status == "succeeded"
    fitted = result.results[1].outputs
    scaled_train = fitted["data"].frame
    scaled_validation = result.results[2].outputs["data"].frame
    pd.testing.assert_frame_equal(
        scaled_train,
        pd.DataFrame({"target": [0, 1], "x": [-1.0, 1.0], "y": [-1.0, 1.0]}, index=[2, 9]),
    )
    pd.testing.assert_frame_equal(
        scaled_validation, pd.DataFrame({"target": [1], "x": [3.0], "y": [3.0]}, index=[13])
    )
    assert training["x"].tolist() == [0, 4]
    assert validation["x"].tolist() == [8]

    restored = run_model_load(
        config={"expected_kind": "sklearn.transformer"},
        inputs={"artifact": fitted["model_file"]},
        context=BlockContext(run_id="inference", artifacts=store),
        log=lambda _: None,
    )["model"]
    scaled_inference = run_transform(
        config={}, inputs={"model": restored, "data": Dataset(pd.DataFrame({"x": [10], "y": [0]}))}
    )["data"].frame
    assert scaled_inference.iloc[0].tolist() == pytest.approx([4.0, -2.0])
