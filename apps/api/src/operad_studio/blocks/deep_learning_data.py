"""Prepare project image and text data for PyTorch blocks."""

from __future__ import annotations

import io
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from itertools import islice
from math import isfinite
from typing import Any, Literal

import pandas as pd
import torch
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, DATASET, TENSOR_DATASET
from operad_studio.blocks.values import TensorDataset, as_artifact, as_dataset

_TOKEN_PATTERN = re.compile(r"\w+|[^\w\s]")
_PADDING_ID = 0
_UNKNOWN_ID = 1
_FIRST_TOKEN_ID = 2
_VOCABULARY_KIND = "text.vocabulary"


class ImageDatasetConfig(BaseModel):
    file_id_column: str = Field(
        default="file_id", min_length=1, description="Column of stored project image file IDs."
    )
    label_column: str = Field(default="", description="Optional column of labels.")
    width: int = Field(default=224, ge=1, description="Output image width in pixels.")
    height: int = Field(default=224, ge=1, description="Output image height in pixels.")


class FitVocabularyConfig(BaseModel):
    text_column: str = Field(default="text", min_length=1, description="Training text column.")
    max_tokens: int = Field(
        default=20_000, ge=3, description="Vocabulary size limit including padding and unknown IDs."
    )
    max_length: int = Field(default=128, ge=1, description="Output sequence length in tokens.")
    lowercase: bool = Field(default=True, description="Case-fold text before tokenizing.")


class TextDatasetConfig(BaseModel):
    text_column: str = Field(default="text", min_length=1, description="Column of text strings.")
    label_column: str = Field(default="", description="Optional column of labels.")


class _Vocabulary(BaseModel):
    """Versioned JSON artifact, with learned tokens ordered by their ID."""

    model_config = ConfigDict(strict=True, extra="forbid")

    version: Literal[1]
    tokens: list[str] = Field(min_length=1)
    max_length: int = Field(ge=1)
    lowercase: bool

    @field_validator("tokens")
    @classmethod
    def _validate_tokens(cls, tokens: list[str]) -> list[str]:
        if not all(tokens) or len(set(tokens)) != len(tokens):
            raise ValueError("vocabulary tokens must be non-empty and unique")
        return tokens


IMAGE_DATASET = BlockDefinition.from_config_model(
    id="deep_learning.image_dataset",
    category="Deep learning",
    name="Prepare Image Dataset",
    version="0.1.0",
    description="Read project images from a manifest and resize them into an RGB tensor batch.",
    config_model=ImageDatasetConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=TENSOR_DATASET),),
)

FIT_VOCABULARY = BlockDefinition.from_config_model(
    id="deep_learning.fit_vocabulary",
    category="Deep learning",
    name="Fit Text Vocabulary",
    version="0.1.0",
    description="Learn a reusable vocabulary and tokenization settings from training text.",
    config_model=FitVocabularyConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="vocabulary", data_type=ARTIFACT),),
)

TEXT_DATASET = BlockDefinition.from_config_model(
    id="deep_learning.text_dataset",
    category="Deep learning",
    name="Prepare Text Dataset",
    version="0.1.0",
    description="Encode a text column into padded token IDs and attention masks.",
    config_model=TextDatasetConfig,
    inputs=(Port(name="data", data_type=DATASET), Port(name="vocabulary", data_type=ARTIFACT)),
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
    from PIL import Image, ImageOps
    from torchvision.transforms.v2.functional import pil_to_tensor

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


def _texts(frame: pd.DataFrame, column: str) -> list[str]:
    texts = []
    for row, value in enumerate(_column_values(frame, column), start=1):
        if not isinstance(value, str):
            raise ValueError(f"text column {column!r} requires a string at row {row}")
        texts.append(value)
    return texts


def _tokens(text: str, *, lowercase: bool) -> Iterator[str]:
    if lowercase:
        text = text.casefold()
    return (match.group() for match in _TOKEN_PATTERN.finditer(text))


def run_fit_vocabulary(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext
) -> Mapping[str, ArtifactRef]:
    settings = FitVocabularyConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    counts: Counter[str] = Counter()
    for text in _texts(frame, settings.text_column):
        counts.update(_tokens(text, lowercase=settings.lowercase))
    if not counts:
        raise ValueError("training text contains no tokens")

    ranked = sorted(counts, key=lambda token: (-counts[token], token))
    vocabulary = _Vocabulary(
        version=1,
        tokens=ranked[: settings.max_tokens - _FIRST_TOKEN_ID],
        max_length=settings.max_length,
        lowercase=settings.lowercase,
    )
    ref = context.emit_artifact(vocabulary.model_dump_json().encode("utf-8"), kind=_VOCABULARY_KIND)
    return {"vocabulary": ref}


def run_text_dataset(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], context: BlockContext
) -> Mapping[str, TensorDataset]:
    settings = TextDatasetConfig.model_validate(config)
    frame = as_dataset(inputs["data"]).frame
    texts = _texts(frame, settings.text_column)
    labels = _labels(frame, settings.label_column)
    ref = as_artifact(inputs["vocabulary"])
    kind = context.get_artifact_metadata(ref).kind
    if kind != _VOCABULARY_KIND:
        raise ValueError(f"expected {_VOCABULARY_KIND!r} artifact, got {kind!r}")
    try:
        vocabulary = _Vocabulary.model_validate_json(context.read_artifact(ref))
    except ValidationError as error:
        raise ValueError(f"invalid text vocabulary artifact {ref.id!r}") from error

    token_ids = {
        token: index for index, token in enumerate(vocabulary.tokens, start=_FIRST_TOKEN_ID)
    }
    features = torch.full((len(texts), vocabulary.max_length), _PADDING_ID, dtype=torch.int64)
    for row, text in enumerate(texts):
        tokens = islice(_tokens(text, lowercase=vocabulary.lowercase), vocabulary.max_length)
        encoded = [token_ids.get(token, _UNKNOWN_ID) for token in tokens]
        features[row, : len(encoded)] = torch.tensor(encoded, dtype=torch.int64)

    return {
        "data": TensorDataset(
            features=features,
            labels=labels,
            attention_mask=features.ne(_PADDING_ID),
            vocabulary_size=len(vocabulary.tokens) + _FIRST_TOKEN_ID,
        )
    }


DEEP_LEARNING_DATA_BLOCKS = (IMAGE_DATASET, FIT_VOCABULARY, TEXT_DATASET)
DEEP_LEARNING_DATA_RUNNERS: dict[str, BlockRunnerLike] = {
    IMAGE_DATASET.id: run_image_dataset,
    FIT_VOCABULARY.id: run_fit_vocabulary,
    TEXT_DATASET.id: run_text_dataset,
}
