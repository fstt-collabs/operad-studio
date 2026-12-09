"""Dataset column, row, and value preparation blocks."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from numbers import Real
from typing import Any, Literal, cast

import pandas as pd
from pydantic import BaseModel, Field, model_validator

from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port, visible_when
from operad_studio.blocks.types import DATASET
from operad_studio.blocks.values import Dataset, as_dataset

LogSink = Callable[[str], None]

ColumnType = Literal["string", "integer", "float", "boolean", "datetime", "category"]
DateFeature = Literal[
    "year",
    "month",
    "month_name",
    "day",
    "day_of_week",
    "day_name",
    "day_of_year",
    "week",
    "quarter",
    "hour",
    "minute",
    "second",
    "is_weekend",
]


class SelectColumnsConfig(BaseModel):
    columns: list[str] = Field(min_length=1, description="Columns to keep, in output order.")

    @model_validator(mode="after")
    def _validate_columns(self) -> SelectColumnsConfig:
        _validate_unique_columns(self.columns, "columns")
        return self


class RenameColumnsConfig(BaseModel):
    mapping: dict[str, str] = Field(
        min_length=1, description="Map existing column names to their new names."
    )

    @model_validator(mode="after")
    def _validate_mapping(self) -> RenameColumnsConfig:
        if any(not old or not new for old, new in self.mapping.items()):
            raise ValueError("column names cannot be empty")
        _validate_unique_columns(list(self.mapping.values()), "mapping values")
        return self


class DropColumnsConfig(BaseModel):
    columns: list[str] = Field(min_length=1, description="Columns to remove.")

    @model_validator(mode="after")
    def _validate_columns(self) -> DropColumnsConfig:
        _validate_unique_columns(self.columns, "columns")
        return self


class FilterRowsConfig(BaseModel):
    column: str = Field(min_length=1, description="Column to check.")
    operation: Literal[
        "eq",
        "ne",
        "gt",
        "gte",
        "lt",
        "lte",
        "in",
        "not_in",
        "contains",
        "is_missing",
        "not_missing",
    ] = Field(description="Comparison to apply to each row.")
    value: Any = Field(
        default=None,
        description="Comparison value; use a list for in/not_in and text for contains.",
        json_schema_extra=visible_when(
            operation=["eq", "ne", "gt", "gte", "lt", "lte", "in", "not_in", "contains"],
            required_when_visible=True,
        ),
    )
    case_sensitive: bool = Field(
        default=True,
        description="Whether contains checks match letter case.",
        json_schema_extra=visible_when(operation=["contains"]),
    )

    @model_validator(mode="after")
    def _validate_value(self) -> FilterRowsConfig:
        if self.operation in ("is_missing", "not_missing"):
            return self
        if self.value is None:
            raise ValueError("value is required for this operation")
        if self.operation in ("in", "not_in") and not isinstance(self.value, list):
            raise ValueError("in and not_in operations require a list value")
        if self.operation == "contains" and not isinstance(self.value, str):
            raise ValueError("contains requires a text value")
        return self


class HandleMissingConfig(BaseModel):
    strategy: Literal["drop_rows", "fill_value", "mean", "median", "mode"] = Field(
        description="Drop incomplete rows or fill selected columns with a value or statistic."
    )
    columns: list[str] = Field(
        default_factory=list, description="Columns to handle; empty uses all columns."
    )
    fill_value: str | int | float | bool | None = Field(
        default=None,
        description="Value used by the fill_value strategy; it must not be null.",
        json_schema_extra=visible_when(
            strategy=["fill_value"], clear_when_hidden=True, required_when_visible=True
        ),
    )

    @model_validator(mode="after")
    def _validate_settings(self) -> HandleMissingConfig:
        _validate_unique_columns(self.columns, "columns")
        if self.strategy == "fill_value" and self.fill_value is None:
            raise ValueError("fill_value is required when strategy is fill_value")
        if self.strategy != "fill_value" and self.fill_value is not None:
            raise ValueError("fill_value can only be set when strategy is fill_value")
        return self


class CastColumnsConfig(BaseModel):
    columns: dict[str, ColumnType] = Field(
        min_length=1, description="Map column names to the type to convert them to."
    )
    datetime_format: str | None = Field(
        default=None,
        description="Optional strptime format used for datetime columns.",
        json_schema_extra=visible_when(columns={"someValue": ["datetime"]}, clear_when_hidden=True),
    )
    utc: bool = Field(
        default=False,
        description="Normalize parsed datetime columns to UTC.",
        json_schema_extra=visible_when(columns={"someValue": ["datetime"]}, clear_when_hidden=True),
    )

    @model_validator(mode="after")
    def _validate_settings(self) -> CastColumnsConfig:
        if not any(column_type == "datetime" for column_type in self.columns.values()) and (
            self.datetime_format is not None or self.utc
        ):
            raise ValueError("datetime_format and utc require at least one datetime column")
        return self


class EncodeCategoricalConfig(BaseModel):
    columns: list[str] = Field(min_length=1, description="Categorical columns to one-hot encode.")
    drop_first: bool = Field(
        default=False, description="Drop the first category from each encoded column."
    )
    dummy_na: bool = Field(
        default=False, description="Create a separate indicator for missing category values."
    )
    prefix_separator: str = Field(
        default="_", description="Text between the source column and category in output names."
    )

    @model_validator(mode="after")
    def _validate_columns(self) -> EncodeCategoricalConfig:
        _validate_unique_columns(self.columns, "columns")
        return self


class DateFeaturesConfig(BaseModel):
    column: str = Field(min_length=1, description="Column containing date or timestamp values.")
    features: list[DateFeature] = Field(
        min_length=1, description="Date parts to add as new columns."
    )
    prefix: str = Field(
        default="",
        description="Output column prefix; empty uses the source column name.",
    )
    datetime_format: str | None = Field(
        default=None, description="Optional strptime format used to parse the source column."
    )
    utc: bool = Field(default=False, description="Normalize parsed timestamps to UTC.")

    @model_validator(mode="after")
    def _validate_features(self) -> DateFeaturesConfig:
        _validate_unique_columns(self.features, "features")
        return self


_DATA_INPUT = (Port(name="data", data_type=DATASET),)
_DATA_OUTPUT = (Port(name="data", data_type=DATASET),)

SELECT_COLUMNS = BlockDefinition.from_config_model(
    id="data.select_columns",
    category="Data input",
    name="Select Columns",
    version="0.1.0",
    description="Keep selected dataset columns in the configured order.",
    config_model=SelectColumnsConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

RENAME_COLUMNS = BlockDefinition.from_config_model(
    id="data.rename_columns",
    category="Data input",
    name="Rename Columns",
    version="0.1.0",
    description="Rename dataset columns while preserving their values and order.",
    config_model=RenameColumnsConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

DROP_COLUMNS = BlockDefinition.from_config_model(
    id="data.drop_columns",
    category="Data input",
    name="Drop Columns",
    version="0.1.0",
    description="Remove selected columns from a dataset.",
    config_model=DropColumnsConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

FILTER_ROWS = BlockDefinition.from_config_model(
    id="data.filter_rows",
    category="Data input",
    name="Filter Rows",
    version="0.1.0",
    description="Keep rows whose selected column matches a comparison.",
    config_model=FilterRowsConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

HANDLE_MISSING = BlockDefinition.from_config_model(
    id="data.handle_missing",
    category="Data input",
    name="Handle Missing Values",
    version="0.1.0",
    description="Drop rows with missing values or fill selected columns.",
    config_model=HandleMissingConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

CAST_COLUMNS = BlockDefinition.from_config_model(
    id="data.cast_columns",
    category="Data input",
    name="Cast Column Types",
    version="0.1.0",
    description="Convert selected columns to common pandas types.",
    config_model=CastColumnsConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

ENCODE_CATEGORICAL = BlockDefinition.from_config_model(
    id="data.encode_categorical",
    category="Data input",
    name="Encode Categorical Columns",
    version="0.1.0",
    description="Replace selected categorical columns with one-hot indicator columns.",
    config_model=EncodeCategoricalConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

DATE_FEATURES = BlockDefinition.from_config_model(
    id="data.date_features",
    category="Data input",
    name="Derive Date Features",
    version="0.1.0",
    description="Add selected calendar and time features from a date column.",
    config_model=DateFeaturesConfig,
    inputs=_DATA_INPUT,
    outputs=_DATA_OUTPUT,
)

PREPROCESSING_BLOCKS: tuple[BlockDefinition, ...] = (
    SELECT_COLUMNS,
    RENAME_COLUMNS,
    DROP_COLUMNS,
    FILTER_ROWS,
    HANDLE_MISSING,
    CAST_COLUMNS,
    ENCODE_CATEGORICAL,
    DATE_FEATURES,
)


def _validate_unique_columns(columns: Sequence[str], field_name: str) -> None:
    if len(columns) != len(set(columns)):
        raise ValueError(f"{field_name} contains duplicate column names")


def _require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def _require_unique_frame_columns(frame: pd.DataFrame, operation: str) -> None:
    if not frame.columns.is_unique:
        raise ValueError(f"{operation} requires unique dataset column names")


def run_select_columns(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Keep selected columns in the order listed by the config."""
    settings = SelectColumnsConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(frame, "column selection")
    _require_columns(frame, settings.columns)
    result = frame.loc[:, settings.columns].copy()
    log(f"selected {len(settings.columns)} column(s)")
    return {"data": Dataset(result)}


def run_rename_columns(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Rename columns and reject names that would collide in the output."""
    settings = RenameColumnsConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(frame, "column renaming")
    _require_columns(frame, list(settings.mapping))
    renamed = [settings.mapping.get(column, column) for column in frame.columns]
    _require_unique_frame_columns(pd.DataFrame(columns=renamed), "column renaming")
    result = frame.rename(columns=settings.mapping).copy()
    log(f"renamed {len(settings.mapping)} column(s)")
    return {"data": Dataset(result)}


def run_drop_columns(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Return a copy without the selected columns."""
    settings = DropColumnsConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(frame, "column removal")
    _require_columns(frame, settings.columns)
    result = frame.drop(columns=settings.columns).copy()
    log(f"dropped {len(settings.columns)} column(s)")
    return {"data": Dataset(result)}


def run_filter_rows(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Return rows that match one comparison, treating unknown comparisons as false."""
    settings = FilterRowsConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(frame, "row filtering")
    _require_columns(frame, [settings.column])
    series = frame[settings.column]
    operation = settings.operation
    try:
        if operation == "eq":
            mask = series.eq(settings.value)
        elif operation == "ne":
            mask = series.ne(settings.value)
        elif operation == "gt":
            mask = series.gt(settings.value)
        elif operation == "gte":
            mask = series.ge(settings.value)
        elif operation == "lt":
            mask = series.lt(settings.value)
        elif operation == "lte":
            mask = series.le(settings.value)
        elif operation == "in":
            mask = series.isin(settings.value)
        elif operation == "not_in":
            mask = ~series.isin(settings.value)
        elif operation == "contains":
            mask = series.astype("string").str.contains(
                settings.value,
                case=settings.case_sensitive,
                regex=False,
                na=False,
            )
        elif operation == "is_missing":
            mask = series.isna()
        else:
            mask = series.notna()
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"cannot apply {operation!r} to column {settings.column!r}: {exc}"
        ) from exc

    if operation not in ("is_missing", "not_missing"):
        # Comparisons with a missing value never keep the row, including ne/not_in.
        mask = mask & series.notna()
    result = frame.loc[mask.fillna(False)].copy()
    log(f"kept {len(result)} of {len(frame)} row(s)")
    return {"data": Dataset(result)}


def run_handle_missing(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Drop rows or fill missing values in selected columns."""
    settings = HandleMissingConfig.model_validate(config)
    source = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(source, "missing-value handling")
    columns = settings.columns or list(source.columns)
    _require_columns(source, columns)
    frame = source.copy()

    if settings.strategy == "drop_rows":
        frame = frame.dropna(subset=columns or None)
    elif settings.strategy == "fill_value":
        frame.loc[:, columns] = frame.loc[:, columns].fillna(settings.fill_value)
    elif settings.strategy in ("mean", "median"):
        for column in columns:
            series = frame[column]
            if not cast(bool, series.isna().any()):
                continue
            if not pd.api.types.is_numeric_dtype(series.dtype) or pd.api.types.is_bool_dtype(
                series.dtype
            ):
                raise ValueError(f"{settings.strategy} requires numeric column {column!r}")
            if cast(int, series.notna().sum()) == 0:
                raise ValueError(
                    f"cannot fill {column!r} with {settings.strategy}: it has no values"
                )
            value = series.mean() if settings.strategy == "mean" else series.median()
            frame[column] = series.fillna(value)
    else:
        for column in columns:
            series = frame[column]
            if not cast(bool, series.isna().any()):
                continue
            modes = series.mode(dropna=True)
            if modes.empty:
                raise ValueError(f"cannot fill {column!r} with mode because it has no values")
            frame[column] = series.fillna(modes.iloc[0])

    log(f"handled missing values with {settings.strategy} in {len(columns)} column(s)")
    return {"data": Dataset(frame)}


def run_cast_columns(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Convert configured columns to nullable, interoperable pandas dtypes."""
    settings = CastColumnsConfig.model_validate(config)
    source = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(source, "type conversion")
    _require_columns(source, list(settings.columns))
    frame = source.copy()

    for column, column_type in settings.columns.items():
        series = cast(pd.Series, frame[column])
        if column_type == "string":
            converted = series.astype("string")
        elif column_type == "integer":
            converted = cast(pd.Series, pd.to_numeric(series, errors="raise")).astype("Int64")
        elif column_type == "float":
            converted = cast(pd.Series, pd.to_numeric(series, errors="raise")).astype("Float64")
        elif column_type == "boolean":
            converted = _cast_boolean(series)
        elif column_type == "datetime":
            converted = pd.to_datetime(
                series,
                format=settings.datetime_format,
                errors="raise",
                utc=settings.utc,
            )
        else:
            converted = series.astype("category")
        frame[column] = converted

    log(f"converted {len(settings.columns)} column(s)")
    return {"data": Dataset(frame)}


def run_encode_categorical(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """One-hot encode selected string, category, or boolean columns."""
    settings = EncodeCategoricalConfig.model_validate(config)
    source = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(source, "categorical encoding")
    _require_columns(source, settings.columns)
    for column in settings.columns:
        dtype = source[column].dtype
        is_categorical = (
            pd.api.types.is_string_dtype(dtype)
            or pd.api.types.is_object_dtype(dtype)
            or pd.api.types.is_bool_dtype(dtype)
            or isinstance(dtype, pd.CategoricalDtype)
        )
        if not is_categorical:
            raise ValueError(
                f"categorical encoding requires a string or category column: {column!r}"
            )

    frame = pd.get_dummies(
        source,
        columns=settings.columns,
        prefix_sep=settings.prefix_separator,
        drop_first=settings.drop_first,
        dummy_na=settings.dummy_na,
        dtype="uint8",
    )
    if not frame.columns.is_unique:
        duplicates = frame.columns[frame.columns.duplicated()].unique()
        names = ", ".join(map(str, duplicates))
        raise ValueError(f"encoding produced duplicate column names: {names}")
    log(f"one-hot encoded {len(settings.columns)} column(s)")
    return {"data": Dataset(frame)}


def run_date_features(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Add selected date components as new columns without replacing existing values."""
    settings = DateFeaturesConfig.model_validate(config)
    source = as_dataset(inputs["data"]).frame
    _require_unique_frame_columns(source, "date feature derivation")
    _require_columns(source, [settings.column])
    parsed = pd.to_datetime(
        source[settings.column],
        format=settings.datetime_format,
        errors="raise",
        utc=settings.utc,
    )
    prefix = settings.prefix or settings.column
    names = [f"{prefix}_{feature}" for feature in settings.features]
    _require_unique_frame_columns(
        pd.DataFrame(columns=[*source.columns, *names]), "date feature derivation"
    )

    day_of_week = parsed.dt.day_of_week
    components: dict[str, pd.Series] = {
        "year": parsed.dt.year,
        "month": parsed.dt.month,
        "month_name": parsed.dt.month_name(),
        "day": parsed.dt.day,
        "day_of_week": day_of_week,
        "day_name": parsed.dt.day_name(),
        "day_of_year": parsed.dt.day_of_year,
        "week": parsed.dt.isocalendar().week,
        "quarter": parsed.dt.quarter,
        "hour": parsed.dt.hour,
        "minute": parsed.dt.minute,
        "second": parsed.dt.second,
        "is_weekend": day_of_week.ge(5).where(parsed.notna(), pd.NA).astype("boolean"),
    }

    frame = source.copy()
    for feature, name in zip(settings.features, names, strict=True):
        frame[name] = components[feature]
    log(f"derived {len(settings.features)} date feature(s) from {settings.column!r}")
    return {"data": Dataset(frame)}


def _cast_boolean(series: pd.Series) -> pd.Series:
    """Cast common textual and numeric boolean representations strictly."""
    true_values = {"true", "1", "yes", "y"}
    false_values = {"false", "0", "no", "n"}

    def convert(value: Any) -> bool | Any:
        try:
            if bool(pd.isna(value)):
                return pd.NA
        except (TypeError, ValueError):
            pass
        if isinstance(value, bool):
            return value
        if isinstance(value, Real) and value in (0, 1):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().casefold()
            if normalized in true_values:
                return True
            if normalized in false_values:
                return False
        return pd.NA

    converted = series.map(convert).astype("boolean")
    invalid = series.notna() & converted.isna()
    if invalid.any():
        first_invalid = series.loc[invalid].iloc[0]
        raise ValueError(f"cannot convert {first_invalid!r} to a boolean")
    return converted


PREPROCESSING_RUNNERS: dict[str, BlockRunnerLike] = {
    "data.select_columns": run_select_columns,
    "data.rename_columns": run_rename_columns,
    "data.drop_columns": run_drop_columns,
    "data.filter_rows": run_filter_rows,
    "data.handle_missing": run_handle_missing,
    "data.cast_columns": run_cast_columns,
    "data.encode_categorical": run_encode_categorical,
    "data.date_features": run_date_features,
}
