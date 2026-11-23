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
from typing import Any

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


class ScaleConfig(BaseModel):
    columns: list[str] = Field(
        default_factory=list, description="Columns to scale; empty means all numeric columns."
    )


class TrainConfig(BaseModel):
    target: str = Field(min_length=1, description="Column to predict.")


class ExportConfig(BaseModel):
    name: str = Field(min_length=1, description="File name under the app's outputs directory.")


LOAD_CSV = BlockDefinition.from_config_model(
    id="data.load_csv",
    name="Load CSV",
    version="0.1.0",
    description="Read a stored CSV data file into a dataset.",
    config_model=LoadCsvConfig,
    outputs=(Port(name="data", data_type=DATASET),),
)

SCALE = BlockDefinition.from_config_model(
    id="features.scale",
    name="Scale columns",
    version="0.1.0",
    description="Scale the dataset's numeric columns.",
    config_model=ScaleConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

TRAIN = BlockDefinition.from_config_model(
    id="model.train",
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
    name="Export artifact",
    version="0.1.0",
    description="Write a stored artifact to a file in the outputs directory.",
    config_model=ExportConfig,
    inputs=(Port(name="artifact", data_type=ARTIFACT),),
)

REAL_BLOCKS: tuple[BlockDefinition, ...] = (LOAD_CSV, SCALE, TRAIN, EXPORT)


def _require_columns(frame: pd.DataFrame, columns: Iterable[str]) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"missing columns: {', '.join(missing)}")


def run_load_csv(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Read a project data file as CSV and emit it as a dataset."""
    settings = LoadCsvConfig.model_validate(config)
    frame = pd.read_csv(io.BytesIO(context.read_data_file(settings.file_id)))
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
    """Write an artifact's bytes to a named file in the outputs directory."""
    settings = ExportConfig.model_validate(config)
    name = Path(settings.name).name
    if name != settings.name or name in {"", ".", ".."}:
        raise ValueError("export name must be a plain file name")
    ref = as_artifact(inputs["artifact"])
    destination = get_paths().outputs / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(context.read_artifact(ref))
    log(f"exported {ref.id} to {destination}")
    return {}


REAL_RUNNERS: dict[str, BlockRunnerLike] = {
    "data.load_csv": run_load_csv,
    "features.scale": run_scale,
    "model.train": run_train,
    "export.file": run_export,
}
