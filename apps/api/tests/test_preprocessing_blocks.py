"""Tests for dataset preparation blocks."""

from collections.abc import Callable, Mapping
from typing import Any

import pandas as pd
import pytest

from operad_studio.blocks import preprocessing
from operad_studio.blocks.values import Dataset, as_dataset

Runner = Callable[..., Mapping[str, Any]]


def _run(runner: Runner, config: dict[str, Any], frame: pd.DataFrame) -> pd.DataFrame:
    result = runner(config=config, inputs={"data": Dataset(frame)}, log=lambda _: None)
    return as_dataset(result["data"]).frame


def test_select_columns_keeps_requested_order() -> None:
    frame = pd.DataFrame({"a": [1], "b": [2], "c": [3]})

    output = _run(preprocessing.run_select_columns, {"columns": ["c", "a"]}, frame)

    assert list(output.columns) == ["c", "a"]
    with pytest.raises(ValueError, match="missing columns: absent"):
        _run(preprocessing.run_select_columns, {"columns": ["absent"]}, frame)
    with pytest.raises(ValueError, match="columns contains duplicate"):
        _run(preprocessing.run_select_columns, {"columns": ["a", "a"]}, frame)


def test_rename_columns_keeps_values_and_rejects_collisions() -> None:
    frame = pd.DataFrame({"a": [1], "b": [2]})

    output = _run(preprocessing.run_rename_columns, {"mapping": {"a": "x"}}, frame)

    assert list(output.columns) == ["x", "b"]
    assert output["x"].tolist() == [1]
    with pytest.raises(ValueError, match="column renaming requires unique"):
        _run(preprocessing.run_rename_columns, {"mapping": {"a": "b"}}, frame)


def test_drop_columns_returns_a_copy() -> None:
    frame = pd.DataFrame({"a": [1], "b": [2]})

    output = _run(preprocessing.run_drop_columns, {"columns": ["b"]}, frame)

    assert list(output.columns) == ["a"]
    assert list(frame.columns) == ["a", "b"]


@pytest.mark.parametrize(
    ("operation", "value", "expected"),
    [
        ("eq", "a", [1]),
        ("ne", "a", [3, 4]),
        ("gt", 2, [3, 4]),
        ("in", ["a", "b"], [1]),
        ("not_in", ["a", "b"], [3, 4]),
        ("contains", "A", [1, 3]),
        ("is_missing", None, [2]),
        ("not_missing", None, [1, 3, 4]),
    ],
)
def test_filter_rows_applies_comparisons(operation: str, value: Any, expected: list[int]) -> None:
    frame = pd.DataFrame(
        {"text": ["a", None, "Abc", "z"], "number": [1.0, None, 3.0, 4.0], "id": [1, 2, 3, 4]}
    )
    column = "number" if operation == "gt" else "text"
    config: dict[str, Any] = {"column": column, "operation": operation}
    if value is not None:
        config["value"] = value
    if operation == "contains":
        config["case_sensitive"] = False

    output = _run(preprocessing.run_filter_rows, config, frame)

    assert output["id"].tolist() == expected


def test_filter_rows_reports_bad_configurations() -> None:
    frame = pd.DataFrame({"x": [1, 2]})

    with pytest.raises(ValueError, match="value is required"):
        _run(preprocessing.run_filter_rows, {"column": "x", "operation": "eq"}, frame)
    with pytest.raises(ValueError, match="require a list value"):
        _run(
            preprocessing.run_filter_rows,
            {"column": "x", "operation": "in", "value": 1},
            frame,
        )


def test_handle_missing_supports_drop_fill_statistics_and_modes() -> None:
    frame = pd.DataFrame({"x": [1.0, None, 3.0], "label": ["a", "a", None]})

    dropped = _run(preprocessing.run_handle_missing, {"strategy": "drop_rows"}, frame)
    assert dropped["x"].tolist() == [1.0]
    assert dropped["label"].tolist() == ["a"]

    filled = _run(
        preprocessing.run_handle_missing,
        {"strategy": "fill_value", "fill_value": 0, "columns": ["x"]},
        frame,
    )
    assert filled["x"].tolist() == [1.0, 0, 3.0]

    averaged = _run(preprocessing.run_handle_missing, {"strategy": "mean", "columns": ["x"]}, frame)
    assert averaged["x"].tolist() == [1.0, 2.0, 3.0]

    moded = _run(
        preprocessing.run_handle_missing, {"strategy": "mode", "columns": ["label"]}, frame
    )
    assert moded["label"].tolist() == ["a", "a", "a"]
    assert frame.isna().sum().sum() == 2


def test_handle_missing_uses_all_columns_including_non_string_labels() -> None:
    frame = pd.DataFrame({0: [1.0, None], "name": ["a", "b"]})

    output = _run(preprocessing.run_handle_missing, {"strategy": "drop_rows"}, frame)

    assert output[0].tolist() == [1.0]
    assert list(output.columns) == [0, "name"]


def test_cast_columns_converts_nullable_types() -> None:
    frame = pd.DataFrame(
        {
            "int": ["1", "2"],
            "float": ["1.5", "2.5"],
            "flag": ["yes", "NO"],
            "when": ["2024-01-02", "2024-12-31"],
            "category": ["a", "b"],
        }
    )

    output = _run(
        preprocessing.run_cast_columns,
        {
            "columns": {
                "int": "integer",
                "float": "float",
                "flag": "boolean",
                "when": "datetime",
                "category": "category",
            },
            "datetime_format": "%Y-%m-%d",
        },
        frame,
    )

    assert output["int"].tolist() == [1, 2]
    assert output["float"].tolist() == [1.5, 2.5]
    assert output["flag"].tolist() == [True, False]
    assert output["when"].dt.year.tolist() == [2024, 2024]
    assert isinstance(output["category"].dtype, pd.CategoricalDtype)

    with pytest.raises(ValueError, match="cannot convert 'maybe' to a boolean"):
        _run(
            preprocessing.run_cast_columns,
            {"columns": {"flag": "boolean"}},
            pd.DataFrame({"flag": ["yes", "maybe"]}),
        )
    with pytest.raises(ValueError, match="require at least one datetime column"):
        _run(
            preprocessing.run_cast_columns,
            {"columns": {"int": "integer"}, "utc": True},
            frame,
        )


def test_encode_categorical_supports_drop_first_and_missing_indicators() -> None:
    frame = pd.DataFrame({"color": ["red", "blue", None], "id": [1, 2, 3]})

    output = _run(
        preprocessing.run_encode_categorical,
        {"columns": ["color"], "drop_first": True, "dummy_na": True, "prefix_separator": ":"},
        frame,
    )

    assert list(output.columns) == ["id", "color:red", "color:nan"]
    assert output["color:red"].tolist() == [1, 0, 0]
    assert output["color:nan"].tolist() == [0, 0, 1]

    with pytest.raises(ValueError, match="requires a string or category column"):
        _run(
            preprocessing.run_encode_categorical,
            {"columns": ["id"]},
            frame,
        )


def test_date_features_adds_named_components() -> None:
    frame = pd.DataFrame({"when": ["2024-01-03", "2024-12-31"]}, index=[7, 9])

    output = _run(
        preprocessing.run_date_features,
        {
            "column": "when",
            "features": ["year", "month", "week", "day_name", "is_weekend"],
            "datetime_format": "%Y-%m-%d",
        },
        frame,
    )

    assert output.index.tolist() == [7, 9]
    assert output["when_year"].tolist() == [2024, 2024]
    assert output["when_month"].tolist() == [1, 12]
    assert output["when_day_name"].tolist() == ["Wednesday", "Tuesday"]
    assert output["when_is_weekend"].tolist() == [False, False]

    with pytest.raises(ValueError, match="date feature derivation requires unique"):
        _run(
            preprocessing.run_date_features,
            {"column": "when", "features": ["year"], "prefix": "when"},
            frame.assign(when_year=[0, 0]),
        )
