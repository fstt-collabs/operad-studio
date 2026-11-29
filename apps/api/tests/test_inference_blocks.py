"""Tests for applying fitted models to tabular datasets."""

import numpy as np
import pandas as pd
import pytest
from sklearn.decomposition import PCA
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from operad_studio.blocks.contracts import BlockDefinition
from operad_studio.blocks.inference import (
    PREDICT,
    PREDICT_PROBA,
    TRANSFORM,
    run_predict,
    run_predict_proba,
    run_transform,
)
from operad_studio.blocks.types import DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_dataset


@pytest.mark.parametrize(
    ("definition", "config_fields"),
    [
        (PREDICT, {"features", "prediction_column"}),
        (PREDICT_PROBA, {"features", "probability_prefix"}),
        (TRANSFORM, {"features"}),
    ],
)
def test_inference_definition(definition: BlockDefinition, config_fields: set[str]) -> None:
    assert [(port.name, port.data_type) for port in definition.inputs] == [
        ("data", DATASET),
        ("model", MODEL),
    ]
    assert [(port.name, port.data_type) for port in definition.outputs] == [("data", DATASET)]
    assert set(definition.config_schema["properties"]) == config_fields


def test_predict_uses_fitted_feature_order_and_preserves_input() -> None:
    training = pd.DataFrame({"x": [1, 2, 3, 4], "y": [1, 4, 2, 3]})
    estimator = LinearRegression().fit(training, 2 * training["x"] + training["y"])
    frame = pd.DataFrame({"y": [5, 8], "id": ["a", "b"], "x": [6, 7]}, index=[12, 4])
    original = frame.copy()

    result = run_predict(
        config={"prediction_column": "estimate"},
        inputs={"data": Dataset(frame), "model": Model(estimator)},
    )

    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["y", "id", "x", "estimate"]
    assert output["estimate"].tolist() == pytest.approx([17, 22])
    pd.testing.assert_frame_equal(output.drop(columns="estimate"), original)
    pd.testing.assert_frame_equal(frame, original)


def test_predict_can_select_features_for_a_model_without_fitted_column_names() -> None:
    estimator = LinearRegression().fit([[1], [2]], [2, 4])
    frame = pd.DataFrame({"ignored": [0], "x": [3]})
    with pytest.warns(UserWarning, match="was fitted without feature names"):
        result = run_predict(
            config={"features": ["x"]}, inputs={"data": Dataset(frame), "model": Model(estimator)}
        )
    assert as_dataset(result["data"]).frame["prediction"].tolist() == pytest.approx([6])


def test_predict_reports_incompatible_inputs() -> None:
    frame = pd.DataFrame({"x": [1, 2], "prediction": ["keep", "keep"]})
    estimator = LinearRegression().fit(frame[["x"]], [2, 4])
    with pytest.raises(ValueError, match="output column 'prediction' already exists"):
        run_predict(config={}, inputs={"data": Dataset(frame), "model": Model(estimator)})
    with pytest.raises(ValueError, match="missing feature columns: x"):
        run_predict(
            config={}, inputs={"data": Dataset(frame.drop(columns="x")), "model": Model(estimator)}
        )
    with pytest.raises(TypeError, match="StandardScaler does not support predict"):
        run_predict(
            config={"prediction_column": "estimate"},
            inputs={"data": Dataset(frame), "model": Model(StandardScaler().fit(frame[["x"]]))},
        )


def test_predict_proba_appends_columns_in_class_order() -> None:
    training = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6]})
    estimator = LogisticRegression().fit(training, ["z", "z", "a", "a", "m", "m"])
    frame = pd.DataFrame({"id": ["a", "b"], "x": [4, 1]}, index=[7, 2])
    original = frame.copy()
    columns = ["p_a", "p_m", "p_z"]

    result = run_predict_proba(
        config={"probability_prefix": "p_"},
        inputs={"data": Dataset(frame), "model": Model(estimator)},
    )

    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["id", "x", *columns]
    np.testing.assert_allclose(output[columns], estimator.predict_proba(frame[["x"]]))
    pd.testing.assert_frame_equal(output.drop(columns=columns), original)
    pd.testing.assert_frame_equal(frame, original)


def test_predict_proba_reports_incompatible_inputs() -> None:
    frame = pd.DataFrame({"x": [1, 2], "probability_a": [0.5, 0.5]})
    with pytest.raises(ValueError, match="probability columns already exist: probability_a"):
        run_predict_proba(
            config={},
            inputs={
                "data": Dataset(frame),
                "model": Model(LogisticRegression().fit(frame[["x"]], ["a", "b"])),
            },
        )
    with pytest.raises(TypeError, match="LinearRegression does not support predict_proba"):
        run_predict_proba(
            config={},
            inputs={
                "data": Dataset(frame),
                "model": Model(LinearRegression().fit(frame[["x"]], [2, 4])),
            },
        )


@pytest.mark.parametrize("output_type", ["default", "pandas"])
def test_transform_preserves_other_columns_and_does_not_mutate_input(output_type: str) -> None:
    training = pd.DataFrame({"x": [1.0, 5.0]})
    estimator = StandardScaler(copy=False).set_output(transform=output_type).fit(training)
    frame = pd.DataFrame({"x": [7.0, 3.0], "target": ["a", "b"]}, index=[12, 4])
    original = frame.copy()

    result = run_transform(config={}, inputs={"data": Dataset(frame), "model": Model(estimator)})

    expected = pd.DataFrame({"target": ["a", "b"], "x": [2.0, 0.0]}, index=frame.index)
    pd.testing.assert_frame_equal(as_dataset(result["data"]).frame, expected)
    pd.testing.assert_frame_equal(frame, original)


def test_transform_falls_back_when_features_cannot_be_named() -> None:
    training = pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [3.0, 1.0, 2.0]})
    estimator = make_pipeline(FunctionTransformer(), PCA(n_components=1)).fit(training)
    frame = pd.DataFrame({"x": [2.0], "y": [1.0], "id": ["keep"]}, index=[9])

    result = run_transform(config={}, inputs={"data": Dataset(frame), "model": Model(estimator)})

    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["id", "feature_1"]
    assert output.index.tolist() == [9]
    assert output["feature_1"].tolist() == pytest.approx(
        np.ravel(estimator.transform(frame[["x", "y"]]))
    )


def test_transform_keeps_sparse_features_and_their_names() -> None:
    training = pd.DataFrame({"color": ["blue", "green", "green"]})
    estimator = OneHotEncoder().fit(training)
    frame = pd.DataFrame({"color": ["green", "blue"], "id": [101, 102]}, index=[8, 3])

    result = run_transform(config={}, inputs={"data": Dataset(frame), "model": Model(estimator)})

    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["id", "color_blue", "color_green"]
    assert output["id"].tolist() == [101, 102]
    pd.testing.assert_index_equal(output.index, frame.index)
    encoded = output.drop(columns="id").sparse.to_dense()
    np.testing.assert_array_equal(encoded, [[0.0, 1.0], [1.0, 0.0]])

    collision = frame.assign(color_blue=12)
    with pytest.raises(ValueError, match="transformed columns already exist: color_blue"):
        run_transform(config={}, inputs={"data": Dataset(collision), "model": Model(estimator)})
