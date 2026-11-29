"""Tests for dataset splitting, sampling, joining, and aggregation blocks."""

import pandas as pd
import pytest
from pandas.errors import MergeError
from sklearn.model_selection import KFold

from operad_studio.blocks import dataset
from operad_studio.blocks.values import Dataset, as_dataset


def _log(_: str) -> None:
    return None


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": range(12),
            "group": ["a", "b"] * 6,
            "value": [1.0, 2.0] * 6,
        },
        index=range(100, 112),
    )


def _split(config: dict[str, object], frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    result = dataset.run_train_test_split(config=config, inputs={"data": Dataset(frame)}, log=_log)
    return as_dataset(result["train"]).frame, as_dataset(result["test"]).frame


def test_train_test_split_partitions_rows_without_mutating_input() -> None:
    frame = _frame()
    original = frame.copy()

    train, test = _split({"test_size": 0.25, "random_state": 7}, frame)

    assert len(test) == 3
    assert len(train) == 9
    assert set(train.index).isdisjoint(set(test.index))
    pd.testing.assert_frame_equal(pd.concat([train, test]).sort_index(), frame.sort_index())
    pd.testing.assert_frame_equal(frame, original)


def test_train_test_split_stratifies_and_reports_bad_inputs() -> None:
    frame = _frame()
    _, test = _split({"test_size": 0.5, "stratify_column": "group", "random_state": 3}, frame)
    assert test["group"].value_counts().to_dict() == {"a": 3, "b": 3}

    with pytest.raises(ValueError, match="stratified splitting requires shuffle"):
        _split({"shuffle": False, "stratify_column": "group"}, frame)
    with pytest.raises(ValueError, match="missing columns: missing"):
        _split({"stratify_column": "missing"}, frame)
    with pytest.raises(ValueError, match="at least two rows"):
        _split({}, frame.iloc[:1])


def test_k_fold_split_selects_the_requested_fold() -> None:
    frame = _frame()
    config = {"n_splits": 3, "fold": 2, "shuffle": True, "random_state": 0}
    result = dataset.run_k_fold_split(config=config, inputs={"data": Dataset(frame)}, log=_log)
    train = as_dataset(result["train"]).frame
    test = as_dataset(result["test"]).frame

    train_indices, test_indices = list(
        KFold(**{k: v for k, v in config.items() if k != "fold"}).split(frame)
    )[1]
    assert train.index.tolist() == frame.index[train_indices].tolist()
    assert test.index.tolist() == frame.index[test_indices].tolist()

    with pytest.raises(ValueError, match="fold must be between 1 and 3"):
        dataset.run_k_fold_split(
            config={**config, "fold": 4}, inputs={"data": Dataset(frame)}, log=_log
        )
    with pytest.raises(ValueError, match="3-fold split requires at least 3 rows"):
        dataset.run_k_fold_split(config=config, inputs={"data": Dataset(frame.iloc[:2])}, log=_log)
    with pytest.raises(ValueError, match="random_state requires shuffle"):
        dataset.run_k_fold_split(
            config={"shuffle": False, "random_state": 1},
            inputs={"data": Dataset(frame)},
            log=_log,
        )


def test_sample_supports_fractions_counts_and_replacement() -> None:
    frame = _frame()

    def sample(config: dict[str, object]) -> pd.DataFrame:
        result = dataset.run_sample(config=config, inputs={"data": Dataset(frame)}, log=_log)
        return as_dataset(result["data"]).frame

    assert len(sample({"fraction": 0.5, "random_state": 1})) == 6
    first = sample({"n_samples": 4, "random_state": 1})
    assert first.index.tolist() == sample({"n_samples": 4, "random_state": 1}).index.tolist()
    assert len(sample({"n_samples": 20, "replace": True, "random_state": 1})) == 20

    with pytest.raises(ValueError, match="cannot exceed the number of rows"):
        sample({"n_samples": 20})


def test_join_keeps_both_key_columns_when_names_differ() -> None:
    left = pd.DataFrame({"key": [1, 2], "value": [10, 20]})
    right = pd.DataFrame({"other": [2, 3], "value": [200, 300]})

    result = dataset.run_join(
        config={"how": "inner", "left_on": ["key"], "right_on": ["other"]},
        inputs={"left": Dataset(left), "right": Dataset(right)},
        log=_log,
    )
    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["key", "value_left", "other", "value_right"]
    assert output["key"].tolist() == [2]

    cross = dataset.run_join(
        config={"how": "cross"},
        inputs={"left": Dataset(left), "right": Dataset(right)},
        log=_log,
    )
    assert len(as_dataset(cross["data"]).frame) == 4


def test_join_rejects_collisions_missing_keys_and_invalid_config() -> None:
    left = pd.DataFrame({"key": [1, 2], "value": [10, 20], "value_left": [0, 0]})
    right = pd.DataFrame({"key": [1, 3], "value": [100, 300]})
    inputs = {"left": Dataset(left), "right": Dataset(right)}

    with pytest.raises(ValueError, match="duplicate columns"):
        dataset.run_join(config={"on": ["key"]}, inputs=inputs, log=_log)
    with pytest.raises(ValueError, match="missing columns: absent"):
        dataset.run_join(
            config={"on": ["absent"]},
            inputs={"left": Dataset(left.iloc[:, :1]), "right": Dataset(right)},
            log=_log,
        )
    with pytest.raises(MergeError):
        dataset.run_join(
            config={"on": ["key"], "validate_relationship": "one_to_one"},
            inputs={
                "left": Dataset(pd.DataFrame({"key": [1, 1]})),
                "right": Dataset(pd.DataFrame({"key": [1, 1]})),
            },
            log=_log,
        )
    with pytest.raises(ValueError, match="either on or the left_on/right_on pair"):
        dataset.run_join(config={"on": ["key"], "left_on": ["key"]}, inputs=inputs, log=_log)
    with pytest.raises(ValueError, match="cross joins do not accept join columns"):
        dataset.run_join(config={"how": "cross", "on": ["key"]}, inputs=inputs, log=_log)


def test_group_by_aggregates_columns_and_names_outputs() -> None:
    frame = pd.DataFrame(
        {
            "group": ["b", "a", "b", "a"],
            "value": [1.0, 2.0, 3.0, 4.0],
            "count": [1, 2, 3, 4],
        }
    )

    result = dataset.run_group_by(
        config={
            "group_by": ["group"],
            "columns": ["value", "count"],
            "aggregation": "sum",
            "sort": True,
        },
        inputs={"data": Dataset(frame)},
        log=_log,
    )
    output = as_dataset(result["data"]).frame
    assert list(output.columns) == ["group", "value_sum", "count_sum"]
    assert output.to_dict("list") == {
        "group": ["a", "b"],
        "value_sum": [6.0, 4.0],
        "count_sum": [6, 4],
    }


def test_group_by_can_drop_or_keep_missing_groups() -> None:
    frame = pd.DataFrame({"group": ["a", None], "value": [1.0, 5.0]})

    def groups(config: dict[str, object]) -> list[object]:
        result = dataset.run_group_by(
            config={"group_by": ["group"], "columns": ["value"], **config},
            inputs={"data": Dataset(frame)},
            log=_log,
        )
        return as_dataset(result["data"]).frame["group"].tolist()

    assert groups({"drop_missing_groups": True}) == ["a"]
    assert len(groups({"drop_missing_groups": False})) == 2


def test_group_by_rejects_overlapping_and_missing_columns() -> None:
    frame = pd.DataFrame({"group": ["a", "b"], "value": [1.0, 2.0]})

    with pytest.raises(ValueError, match="grouping columns cannot also be aggregation"):
        dataset.run_group_by(
            config={"group_by": ["group"], "columns": ["group"]},
            inputs={"data": Dataset(frame)},
            log=_log,
        )
    with pytest.raises(ValueError, match="aggregation output names cannot match grouping"):
        dataset.run_group_by(
            config={"group_by": ["value_mean"], "columns": ["value"]},
            inputs={"data": Dataset(frame.assign(value_mean=["a", "b"]))},
            log=_log,
        )
    with pytest.raises(ValueError, match="missing columns: absent"):
        dataset.run_group_by(
            config={"group_by": ["group"], "columns": ["absent"]},
            inputs={"data": Dataset(frame)},
            log=_log,
        )
