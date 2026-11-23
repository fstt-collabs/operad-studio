"""Real blocks backed by pandas and scikit-learn.

These complement the mocks in :mod:`operad_studio.blocks.builtins`. Together
they form one end-to-end pipeline: load a stored CSV into a dataset, scale its
numeric columns, fit a model that emits a fitted artifact, and export that
artifact to a file in the app's outputs directory. The values passed between
blocks are the payloads defined in :mod:`operad_studio.blocks.values`.
"""

from __future__ import annotations

import io
import pickle
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from pandas.api.types import is_numeric_dtype
from pydantic import BaseModel, Field
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from sklearn.tree import DecisionTreeRegressor

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, MODEL
from operad_studio.blocks.values import Dataset, Model, as_artifact, as_dataset
from operad_studio.paths import get_paths

LogSink = Callable[[str], None]
EstimatorName = Literal["linear_regression", "decision_tree_regressor"]

_ESTIMATORS = {
    "linear_regression": LinearRegression,
    "decision_tree_regressor": DecisionTreeRegressor,
}


class LoadCsvConfig(BaseModel):
    file_id: str = Field(min_length=1, description="Id of a data file in the run's project.")


class ScaleConfig(BaseModel):
    strategy: Literal["standardize", "normalize"] = "standardize"
    columns: list[str] = Field(
        default_factory=list,
        description="Numeric columns to scale; empty means every numeric column.",
    )


class TrainConfig(BaseModel):
    target: str = Field(min_length=1, description="Numeric column to predict.")
    features: list[str] = Field(
        default_factory=list,
        description="Feature columns; empty means every column except the target.",
    )
    estimator: EstimatorName = "linear_regression"
    test_size: float = Field(default=0.2, gt=0, lt=1, description="Fraction held out for scoring.")
    random_state: int = 0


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
    description="Scale numeric columns of a dataset.",
    config_model=ScaleConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)

TRAIN = BlockDefinition.from_config_model(
    id="model.train",
    name="Train model",
    version="0.1.0",
    description="Fit an estimator and emit it as a model and a fitted artifact.",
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


def run_load_csv(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Read a project data file as CSV and emit it as a dataset."""
    settings = LoadCsvConfig.model_validate(config)
    content = context.read_data_file(settings.file_id)
    try:
        frame = pd.read_csv(io.BytesIO(content))
    except Exception as error:
        raise ValueError(
            f"could not read data file {settings.file_id!r} as CSV: {error}"
        ) from error
    log(f"loaded {len(frame)} rows and {len(frame.columns)} columns from {settings.file_id}")
    return {"data": Dataset(frame)}


def run_scale(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: LogSink
) -> Mapping[str, Any]:
    """Scale the chosen numeric columns, leaving the upstream frame intact."""
    settings = ScaleConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame.copy()
    columns = settings.columns or [
        str(name) for name in frame.columns if is_numeric_dtype(frame[name])
    ]
    missing = [name for name in columns if name not in frame.columns]
    if missing:
        raise ValueError(f"unknown column(s): {', '.join(missing)}")
    non_numeric = [name for name in columns if not is_numeric_dtype(frame[name])]
    if non_numeric:
        raise ValueError(f"column(s) are not numeric: {', '.join(non_numeric)}")
    if not columns:
        raise ValueError("no numeric columns to scale")
    scaler = StandardScaler() if settings.strategy == "standardize" else MinMaxScaler()
    values = scaler.fit_transform(frame[columns])
    # Assigning a frame (rather than the raw array) lets pandas widen integer
    # columns to floats under copy-on-write instead of rejecting the values.
    frame[columns] = pd.DataFrame(values, columns=columns, index=frame.index)
    log(f"{settings.strategy}d {len(columns)} column(s)")
    return {"data": Dataset(frame)}


def run_train(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext, log: LogSink
) -> Mapping[str, Any]:
    """Fit an estimator, score it on a holdout, and persist it as an artifact."""
    settings = TrainConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    if settings.target not in frame.columns:
        raise ValueError(f"unknown target column {settings.target!r}")
    if not is_numeric_dtype(frame[settings.target]):
        raise ValueError(f"target column {settings.target!r} must be numeric")
    names = settings.features or [str(name) for name in frame.columns if name != settings.target]
    missing = [name for name in names if name not in frame.columns]
    if missing:
        raise ValueError(f"unknown feature column(s): {', '.join(missing)}")
    non_numeric = [name for name in names if not is_numeric_dtype(frame[name])]
    if non_numeric:
        raise ValueError(f"feature column(s) are not numeric: {', '.join(non_numeric)}")
    if not names:
        raise ValueError("the dataset has no feature columns")
    x_train, x_test, y_train, y_test = train_test_split(
        frame[names],
        frame[settings.target],
        test_size=settings.test_size,
        random_state=settings.random_state,
    )
    estimator = _ESTIMATORS[settings.estimator]().fit(x_train, y_train)
    score = float(estimator.score(x_test, y_test))
    artifact: ArtifactRef = context.emit_artifact(pickle.dumps(estimator), kind="sklearn.model")
    log(f"fitted {settings.estimator} on {len(x_train)} rows; holdout score {score:.4f}")
    return {
        "model": Model(estimator, artifact=artifact, metrics={"holdout_score": score}),
        "model_file": artifact,
    }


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
