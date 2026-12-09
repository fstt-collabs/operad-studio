"""Small real blocks that serve as a reference for block authors.

They are deliberately thin: just enough to show a stored file becoming a
dataset, a dataset being transformed, an estimator being fitted and emitted as
an artifact, and that artifact being exported. Replace them with real blocks
(for example a KMeans trainer) rather than growing them into a library. The
values passed between blocks are the payloads in
:mod:`operad_studio.blocks.values`.
"""

from __future__ import annotations

import io
import pickle
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any, BinaryIO, Literal

import pandas as pd
from pydantic import BaseModel, Field
from sklearn.linear_model import LinearRegression
from sklearn.preprocessing import StandardScaler

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_artifact, as_dataset
from operad_studio.paths import get_paths

LogSink = Callable[[str], None]


class LoadCsvConfig(BaseModel):
    file_id: str = Field(min_length=1, description="Id of a data file in the run's project.")
    text_columns: list[str] = Field(
        default_factory=list,
        description="Read these columns as text and keep leading zeros, empty cells, and NA.",
    )


class LoadJsonConfig(BaseModel):
    file_id: str = Field(min_length=1, description="Id of a JSON data file in the run's project.")
    lines: bool = Field(default=False, description="Read newline-delimited JSON records.")


class LoadExcelConfig(BaseModel):
    file_id: str = Field(min_length=1, description="Id of an Excel data file in the run's project.")
    sheet_name: int | str = Field(
        default=0, description="Sheet index or name to read; defaults to the first sheet."
    )


class ScaleConfig(BaseModel):
    columns: list[str] = Field(
        default_factory=list, description="Columns to scale; empty means all numeric columns."
    )


class TrainConfig(BaseModel):
    target: str = Field(min_length=1, description="Column to predict.")


class ExportConfig(BaseModel):
    name: str = Field(
        min_length=1, description="File name. Project exports add a number if the name is taken."
    )
    location: Literal["outputs", "project"] = Field(
        default="outputs", description="Save under app outputs or as a file in this project."
    )


class ExportDatasetConfig(BaseModel):
    name: str = Field(min_length=1, description="File name ending in .csv, .json, or .xlsx.")
    location: Literal["artifact", "project", "outputs"] = Field(
        default="artifact",
        description=(
            "Artifact: preview or download from the run. Project: save a reusable project file. "
            "Outputs: write to the app's outputs directory."
        ),
    )


LOAD_CSV = BlockDefinition.from_config_model(
    id="data.load_csv",
    category="Data input",
    name="Load CSV",
    version="0.1.0",
    description="Read a stored CSV data file into a dataset.",
    config_model=LoadCsvConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

LOAD_JSON = BlockDefinition.from_config_model(
    id="data.load_json",
    category="Data input",
    name="Load JSON",
    version="0.1.0",
    description="Read a stored JSON data file into a dataset.",
    config_model=LoadJsonConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

LOAD_EXCEL = BlockDefinition.from_config_model(
    id="data.load_excel",
    category="Data input",
    name="Load Excel",
    version="0.1.0",
    description="Read a sheet from a stored Excel workbook into a dataset.",
    config_model=LoadExcelConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

SCALE = BlockDefinition.from_config_model(
    id="features.scale",
    category="Prepare & transform",
    name="Scale columns",
    version="0.1.0",
    description="Scale the dataset's numeric columns.",
    config_model=ScaleConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

TRAIN = BlockDefinition.from_config_model(
    id="model.train",
    category="Train",
    name="Train model",
    version="0.1.0",
    description="Fit a linear regression and emit it as a model artifact.",
    config_model=TrainConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    ),
)

EXPORT = BlockDefinition.from_config_model(
    id="export.file",
    category="Export",
    name="Export artifact",
    version="0.1.0",
    description="Write a stored artifact to app outputs or the current project.",
    config_model=ExportConfig,
    inputs=(Port(name="artifact", data_type=ARTIFACT),),
)

EXPORT_DATASET = BlockDefinition.from_config_model(
    id="export.dataset",
    category="Export",
    name="Export dataset",
    version="0.2.0",
    description="Save a dataset as a run artifact, project file, or output file.",
    config_model=ExportDatasetConfig,
    inputs=(Port(name="data", data_type=DATASET),),
)

REAL_BLOCKS: tuple[BlockDefinition, ...] = (
    LOAD_CSV,
    LOAD_JSON,
    LOAD_EXCEL,
    SCALE,
    TRAIN,
    EXPORT,
    EXPORT_DATASET,
)


def _require_columns(frame: pd.DataFrame, columns: Iterable[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def run_load_csv(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Read a project data file as CSV and emit it as a dataset."""
    settings = LoadCsvConfig.model_validate(config)
    data = io.BytesIO(context.read_data_file(settings.file_id))
    frame = pd.read_csv(data)
    if settings.text_columns:
        _require_columns(frame, settings.text_columns)
        # Missing-value inference is configured per read. Keep its defaults on other columns.
        data.seek(0)
        text = pd.read_csv(data, usecols=settings.text_columns, dtype=str, keep_default_na=False)
        frame[text.columns] = text
    log(f"loaded {len(frame)} rows from {settings.file_id}")
    return {"data": Dataset(frame)}


def read_json_table(data: BinaryIO, *, lines: bool) -> pd.DataFrame:
    return pd.read_json(
        data,
        lines=lines,
        # pandas documents False to disable conversion, but its annotation omits it.
        dtype=False,  # pyright: ignore[reportArgumentType]
        convert_axes=False,
    )


def run_load_json(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Read a project JSON file as a dataset."""
    settings = LoadJsonConfig.model_validate(config)
    frame = read_json_table(
        io.BytesIO(context.read_data_file(settings.file_id)), lines=settings.lines
    )
    log(f"loaded {len(frame)} rows from {settings.file_id}")
    return {"data": Dataset(frame)}


def run_load_excel(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Read a sheet from a project Excel file as a dataset."""
    settings = LoadExcelConfig.model_validate(config)
    frame = pd.read_excel(
        io.BytesIO(context.read_data_file(settings.file_id)), sheet_name=settings.sheet_name
    )
    log(f"loaded {len(frame)} rows from {settings.file_id}")
    return {"data": Dataset(frame)}


def run_scale(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Standardize the chosen columns, or all numeric ones, into a new dataset."""
    settings = ScaleConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame.copy()
    columns = settings.columns or list(frame.select_dtypes(include="number").columns)
    _require_columns(frame, columns)
    values = StandardScaler().fit_transform(frame[columns])
    # A frame assignment lets pandas widen integer columns under copy-on-write.
    frame[columns] = pd.DataFrame(values, columns=columns, index=frame.index)
    log(f"scaled {len(columns)} column(s)")
    return {"data": Dataset(frame)}


def run_train(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit a linear regression and emit the fitted estimator as an artifact."""
    settings = TrainConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    _require_columns(frame, [settings.target])
    estimator = LinearRegression().fit(
        frame.drop(columns=[settings.target]), frame[settings.target]
    )
    ref: ArtifactRef = context.emit_artifact(pickle.dumps(estimator), kind="sklearn.model")
    log(f"fitted LinearRegression as {ref.id}")
    return {"model": Model(estimator, artifact=ref), "model_file": ref}


def run_export(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Write an artifact's bytes to outputs or back into the current project."""
    settings = ExportConfig.model_validate(config)
    name = _validate_export_name(settings.name)
    ref = as_artifact(inputs["artifact"])
    destination = _write_export(name, context.read_artifact(ref), settings.location, context)
    log(f"exported {ref.id} to {destination}")
    return {}


def run_export_dataset(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Serialize a dataset to CSV, JSON, or Excel and save it to the chosen location."""
    settings = ExportDatasetConfig.model_validate(config)
    name = _validate_export_name(settings.name)
    suffix = Path(name).suffix.lower()
    frame = as_dataset(inputs["data"]).frame
    output = io.BytesIO()
    if suffix == ".csv":
        csv_output = io.StringIO()
        frame.to_csv(csv_output, index=False)
        output.write(csv_output.getvalue().encode("utf-8"))
    elif suffix == ".json":
        json_data = frame.to_json(orient="records", indent=2, force_ascii=False)
        if json_data is None:
            raise ValueError("dataset could not be serialized as JSON")
        output.write(json_data.encode("utf-8"))
    elif suffix == ".xlsx":
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            frame.to_excel(writer, index=False, sheet_name="Sheet1")
            for row in writer.sheets["Sheet1"].iter_rows():
                for cell in row:
                    if cell.data_type == "f":
                        cell.data_type = "s"  # The dataset supplied a literal string.
    else:
        raise ValueError("dataset export name must end in .csv, .json, or .xlsx")
    data = output.getvalue()
    if settings.location == "artifact":
        context.emit_artifact(data, kind="dataset.export", filename=name)
        log(f"exported dataset with {len(frame)} rows as run artifact {name}")
        return {}
    destination = _write_export(name, data, settings.location, context)
    log(f"exported dataset with {len(frame)} rows to {destination}")
    return {}


def _validate_export_name(name: str) -> str:
    if (
        not name.strip()
        or name != name.strip()
        or Path(name).name != name
        or "/" in name
        or "\\" in name
        or any(ord(character) < 32 or ord(character) == 127 for character in name)
        or name in {".", ".."}
    ):
        raise ValueError("export name must be a plain file name")
    return name


def _write_export(name: str, data: bytes, location: str, context: BlockContext) -> str:
    if location == "project":
        if context.data_files is None:
            raise RuntimeError("no data file store is available to this run")
        if context.project_id is None:
            raise RuntimeError("cannot save an export without a project")
        saved = context.data_files.save_unique(context.project_id, name, data)
        return f"project file {saved.id} ({saved.name})"

    destination = get_paths().outputs / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    return str(destination)


REAL_RUNNERS: dict[str, BlockRunnerLike] = {
    "data.load_csv": run_load_csv,
    "data.load_json": run_load_json,
    "data.load_excel": run_load_excel,
    "features.scale": run_scale,
    "model.train": run_train,
    "export.file": run_export,
    "export.dataset": run_export_dataset,
}
