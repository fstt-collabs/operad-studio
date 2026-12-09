"""Dataset splitting, sampling, joining, and aggregation blocks."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Literal, cast

import pandas as pd
from pydantic import BaseModel, Field, model_validator
from sklearn.model_selection import KFold, train_test_split

from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port, visible_when
from operad_studio.blocks.types import DATASET
from operad_studio.blocks.values import Dataset, as_dataset

LogSink = Callable[[str], None]


class TrainTestSplitConfig(BaseModel):
    test_size: float = Field(
        default=0.2, gt=0.0, lt=1.0, description="Fraction of rows assigned to the test dataset."
    )
    shuffle: bool = Field(default=True, description="Shuffle rows before splitting.")
    stratify_column: str = Field(
        default="",
        description="Optional column to preserve class proportions across splits.",
        json_schema_extra=visible_when(shuffle=[True], clear_when_hidden=True),
    )
    random_state: int | None = Field(
        default=None,
        ge=0,
        description="Seed used when shuffling rows.",
        json_schema_extra=visible_when(shuffle=[True]),
    )

    @model_validator(mode="after")
    def _validate_stratification(self) -> TrainTestSplitConfig:
        if self.stratify_column and not self.shuffle:
            raise ValueError("stratified splitting requires shuffle to be enabled")
        return self


class KFoldSplitConfig(BaseModel):
    n_splits: int = Field(
        default=5, ge=2, le=20, description="Number of folds to divide rows into."
    )
    fold: int = Field(default=1, ge=1, description="One-based fold number to emit as the test set.")
    shuffle: bool = Field(default=False, description="Shuffle rows before assigning folds.")
    random_state: int | None = Field(
        default=None,
        ge=0,
        description="Seed used when shuffle is enabled.",
        json_schema_extra=visible_when(shuffle=[True], clear_when_hidden=True),
    )

    @model_validator(mode="after")
    def _validate_random_state(self) -> KFoldSplitConfig:
        if self.random_state is not None and not self.shuffle:
            raise ValueError("random_state requires shuffle to be enabled")
        return self


class SampleConfig(BaseModel):
    fraction: float = Field(
        default=0.5,
        gt=0.0,
        le=1.0,
        description="Fraction of rows to sample. Ignored when n_samples is set.",
        json_schema_extra=visible_when(n_samples=[None]),
    )
    n_samples: int | None = Field(
        default=None, ge=1, description="Exact row count to sample instead of using fraction."
    )
    replace: bool = Field(default=False, description="Sample with replacement.")
    random_state: int | None = Field(
        default=None, ge=0, description="Seed used to make the sample reproducible."
    )


_JOIN_KEY_VISIBILITY = visible_when(how=["inner", "left", "right"], clear_when_hidden=True)


class JoinConfig(BaseModel):
    how: Literal["inner", "left", "right", "outer", "cross"] = Field(
        default="inner", description="Join type."
    )
    on: list[str] = Field(
        default=[],
        description="Shared join columns; use with matching names on both sides.",
        json_schema_extra=_JOIN_KEY_VISIBILITY,
    )
    left_on: list[str] = Field(
        default=[],
        description="Join columns from the left dataset.",
        json_schema_extra=_JOIN_KEY_VISIBILITY,
    )
    right_on: list[str] = Field(
        default=[],
        description="Join columns from the right dataset.",
        json_schema_extra=_JOIN_KEY_VISIBILITY,
    )
    left_suffix: str = Field(default="_left", description="Suffix for overlapping left columns.")
    right_suffix: str = Field(default="_right", description="Suffix for overlapping right columns.")
    validate_relationship: (
        Literal["one_to_one", "one_to_many", "many_to_one", "many_to_many"] | None
    ) = Field(default=None, description="Optional relationship constraint for join keys.")

    @model_validator(mode="after")
    def _validate_join_keys(self) -> JoinConfig:
        if self.how == "cross":
            if self.on or self.left_on or self.right_on:
                raise ValueError("cross joins do not accept join columns")
            return self

        if self.on:
            if self.left_on or self.right_on:
                raise ValueError("use either on or the left_on/right_on pair, not both")
            _validate_unique_columns(self.on, "on")
        elif bool(self.left_on) != bool(self.right_on):
            raise ValueError("left_on and right_on must both be provided")
        elif self.left_on:
            _validate_unique_columns(self.left_on, "left_on")
            _validate_unique_columns(self.right_on, "right_on")
            if len(self.left_on) != len(self.right_on):
                raise ValueError("left_on and right_on must contain the same number of columns")
        else:
            raise ValueError("provide shared on columns or both left_on and right_on")
        return self


Aggregation = Literal[
    "count", "sum", "mean", "median", "min", "max", "std", "var", "nunique", "first", "last"
]


class GroupByConfig(BaseModel):
    group_by: list[str] = Field(
        min_length=1, description="Columns whose distinct values define groups."
    )
    columns: list[str] = Field(
        min_length=1, description="Columns to aggregate using the selected function."
    )
    aggregation: Aggregation = Field(
        default="mean", description="Function applied to each selected column."
    )
    drop_missing_groups: bool = Field(
        default=False, description="Drop groups whose key contains a missing value."
    )
    sort: bool = Field(default=False, description="Sort group keys in the output.")

    @model_validator(mode="after")
    def _validate_aggregations(self) -> GroupByConfig:
        _validate_unique_columns(self.group_by, "group_by")
        _validate_unique_columns(self.columns, "columns")
        if set(self.group_by).intersection(self.columns):
            raise ValueError("grouping columns cannot also be aggregation columns")
        aliases = [f"{column}_{self.aggregation}" for column in self.columns]
        if set(aliases).intersection(self.group_by):
            raise ValueError("aggregation output names cannot match grouping columns")
        return self


_SPLIT_OUTPUTS = (Port(name="train", data_type=DATASET), Port(name="test", data_type=DATASET))

TRAIN_TEST_SPLIT = BlockDefinition.from_config_model(
    id="data.train_test_split",
    category="Data input",
    name="Train/Test Split",
    version="0.1.0",
    description="Split a dataset into train and test subsets.",
    config_model=TrainTestSplitConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=_SPLIT_OUTPUTS,
)

K_FOLD_SPLIT = BlockDefinition.from_config_model(
    id="data.k_fold_split",
    category="Data input",
    name="K-Fold Split",
    version="0.1.0",
    description="Select one train/test partition from a k-fold dataset split.",
    config_model=KFoldSplitConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=_SPLIT_OUTPUTS,
)

SAMPLE = BlockDefinition.from_config_model(
    id="data.sample",
    category="Data input",
    name="Sample Rows",
    version="0.1.0",
    description="Select a reproducible random sample of rows from a dataset.",
    config_model=SampleConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

JOIN = BlockDefinition.from_config_model(
    id="data.join",
    category="Data input",
    name="Join Datasets",
    version="0.1.0",
    description="Join two datasets using shared keys or separate keys for each side.",
    config_model=JoinConfig,
    inputs=(Port(name="left", data_type=DATASET), Port(name="right", data_type=DATASET)),
    outputs=(Port(name="data", data_type=DATASET),),
)

GROUP_BY = BlockDefinition.from_config_model(
    id="data.group_by",
    category="Data input",
    name="Group By",
    version="0.1.0",
    description="Aggregate dataset columns within groups.",
    config_model=GroupByConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

DATASET_BLOCKS: tuple[BlockDefinition, ...] = (
    TRAIN_TEST_SPLIT,
    K_FOLD_SPLIT,
    SAMPLE,
    JOIN,
    GROUP_BY,
)


def _validate_unique_columns(columns: list[str], field_name: str) -> None:
    if len(columns) != len(set(columns)):
        raise ValueError(f"{field_name} contains duplicate column names")


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def _require_unique_frame_columns(frame: pd.DataFrame, operation: str) -> None:
    if not frame.columns.is_unique:
        raise ValueError(f"{operation} requires unique dataset column names")


def run_train_test_split(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Split a dataset into train and test frames without changing the input."""
    settings = TrainTestSplitConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    if len(frame) < 2:
        raise ValueError("train/test split requires at least two rows")
    stratify = None
    if settings.stratify_column:
        _require_unique_frame_columns(frame, "stratified splitting")
        _require_columns(frame, [settings.stratify_column])
        stratify = frame[settings.stratify_column]

    train, test = cast(
        tuple[pd.DataFrame, pd.DataFrame],
        train_test_split(
            frame,
            test_size=settings.test_size,
            shuffle=settings.shuffle,
            stratify=stratify,
            random_state=settings.random_state,
        ),
    )
    log(f"split {len(frame)} rows into {len(train)} train and {len(test)} test rows")
    return {"train": Dataset(train), "test": Dataset(test)}


def run_k_fold_split(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Return the selected one-based fold as train and test datasets."""
    settings = KFoldSplitConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    if len(frame) < settings.n_splits:
        raise ValueError(
            f"{settings.n_splits}-fold split requires at least {settings.n_splits} rows"
        )
    if settings.fold > settings.n_splits:
        raise ValueError(f"fold must be between 1 and {settings.n_splits}")

    splitter = KFold(
        n_splits=settings.n_splits,
        shuffle=settings.shuffle,
        random_state=settings.random_state,
    )
    train_indices, test_indices = next(
        pair for index, pair in enumerate(splitter.split(frame), start=1) if index == settings.fold
    )
    train = frame.iloc[train_indices]
    test = frame.iloc[test_indices]
    log(
        f"selected fold {settings.fold}/{settings.n_splits}: "
        f"{len(train)} train and {len(test)} test rows"
    )
    return {"train": Dataset(train), "test": Dataset(test)}


def run_sample(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Return a sampled copy of the input dataset."""
    settings = SampleConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    if settings.n_samples is not None and not settings.replace and settings.n_samples > len(frame):
        raise ValueError("n_samples cannot exceed the number of rows without replacement")
    sample_args: dict[str, Any] = {
        "replace": settings.replace,
        "random_state": settings.random_state,
    }
    if settings.n_samples is None:
        sample_args["frac"] = settings.fraction
    else:
        sample_args["n"] = settings.n_samples
    sampled = frame.sample(**sample_args)
    log(f"sampled {len(sampled)} of {len(frame)} rows")
    return {"data": Dataset(sampled)}


def run_join(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Join two datasets using pandas merge semantics."""
    settings = JoinConfig.model_validate(config)
    left = as_dataset(inputs["left"]).frame
    right = as_dataset(inputs["right"]).frame
    _require_unique_frame_columns(left, "joining")
    _require_unique_frame_columns(right, "joining")
    keys = settings.on or settings.left_on
    _require_columns(left, keys)
    _require_columns(right, settings.on or settings.right_on)

    merged = pd.merge(
        left,
        right,
        how=settings.how,
        on=settings.on or None,
        left_on=settings.left_on or None,
        right_on=settings.right_on or None,
        suffixes=(settings.left_suffix, settings.right_suffix),
        validate=settings.validate_relationship,
        sort=False,
    )
    duplicate_columns = merged.columns[merged.columns.duplicated()].unique()
    if len(duplicate_columns):
        names = ", ".join(map(str, duplicate_columns))
        raise ValueError(
            "join produced duplicate column names after applying suffixes: "
            f"{names}; rename columns or choose different suffixes"
        )
    log(f"joined {len(left)} left and {len(right)} right rows into {len(merged)} rows")
    return {"data": Dataset(merged)}


def run_group_by(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Aggregate selected columns by one or more grouping columns."""
    settings = GroupByConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(frame, "group-by aggregation")
    _require_columns(frame, [*settings.group_by, *settings.columns])
    named_aggregations = {
        f"{column}_{settings.aggregation}": (column, settings.aggregation)
        for column in settings.columns
    }
    grouped = frame.groupby(
        settings.group_by,
        dropna=settings.drop_missing_groups,
        sort=settings.sort,
    ).agg(**named_aggregations)
    result = grouped.reset_index()
    log(f"aggregated {len(frame)} rows into {len(result)} group(s)")
    return {"data": Dataset(result)}


DATASET_RUNNERS: dict[str, BlockRunnerLike] = {
    "data.train_test_split": run_train_test_split,
    "data.k_fold_split": run_k_fold_split,
    "data.sample": run_sample,
    "data.join": run_join,
    "data.group_by": run_group_by,
}
