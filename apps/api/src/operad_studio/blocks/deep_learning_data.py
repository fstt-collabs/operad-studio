"""Prepare project image and text data for PyTorch blocks."""

from __future__ import annotations

import io
from collections.abc import Mapping
from math import isfinite
from typing import Any

import pandas as pd
import torch
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from torchvision.transforms.v2.functional import pil_to_tensor

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import DATASET, TENSOR_DATASET
from operad_studio.blocks.values import TensorDataset, as_dataset


class ImageDatasetConfig(BaseModel):
    file_id_column: str = Field(
        default="file_id", min_length=1, description="Column of stored project image file IDs."
    )
    label_column: str = Field(default="", description="Optional column of labels.")
    width: int = Field(default=224, ge=1, description="Output image width in pixels.")
    height: int = Field(default=224, ge=1, description="Output image height in pixels.")


IMAGE_DATASET = BlockDefinition.from_config_model(
    id="deep_learning.image_dataset",
    name="Prepare Image Dataset",
    version="0.1.0",
    description="Read project images from a manifest and resize them into an RGB tensor batch.",
    config_model=ImageDatasetConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=TENSOR_DATASET),),
)


def _column_values(frame: pd.DataFrame, column: str) -> list[Any]:
    if column not in frame.columns:
        raise ValueError(f"unknown dataset column {column!r}")
    series = frame[column]
    if not isinstance(series, pd.Series):
        raise ValueError(f"dataset column {column!r} must be unique")
    if series.empty:
        raise ValueError("dataset has no rows")
    return series.tolist()


def _labels(frame: pd.DataFrame, column: str) -> tuple[str | int | float | bool, ...] | None:
    if not column:
        return None

    labels = []
    for row, value in enumerate(_column_values(frame, column), start=1):
        if not isinstance(value, (str, int, float, bool)) or (
            isinstance(value, float) and not isfinite(value)
        ):
            raise ValueError(
                f"label column {column!r} requires a string or finite scalar at row {row}"
            )
        labels.append(value)
    return tuple(labels)


def run_image_dataset(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext
) -> Mapping[str, TensorDataset]:
    settings = ImageDatasetConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    file_ids = _column_values(frame, settings.file_id_column)
    labels = _labels(frame, settings.label_column)
    features = torch.empty((len(file_ids), 3, settings.height, settings.width), dtype=torch.float32)

    for index, value in enumerate(file_ids):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"image file ID at row {index + 1} must be a non-empty string")
        file_id = value.strip()
        data = context.read_data_file(file_id)
        try:
            with Image.open(io.BytesIO(data)) as source:
                if getattr(source, "is_animated", False):
                    raise ValueError(
                        f"image file {file_id!r} at row {index + 1} must have one frame"
                    )
                image = ImageOps.exif_transpose(source).convert("RGB")
                image = image.resize((settings.width, settings.height), Image.Resampling.BILINEAR)
        except (OSError, Image.DecompressionBombError) as error:
            raise ValueError(f"cannot decode image file {file_id!r} at row {index + 1}") from error
        features[index] = pil_to_tensor(image)

    return {"data": TensorDataset(features=features.div_(255), labels=labels)}


DEEP_LEARNING_DATA_BLOCKS = (IMAGE_DATASET,)
DEEP_LEARNING_DATA_RUNNERS: dict[str, BlockRunnerLike] = {
    IMAGE_DATASET.id: run_image_dataset,
}
