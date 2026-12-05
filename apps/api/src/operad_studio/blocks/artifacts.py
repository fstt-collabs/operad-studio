"""Blocks that load persisted artifacts from earlier runs as pipeline inputs."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, Field

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.contracts import BlockDefinition, BlockRunnerLike, Port
from operad_studio.blocks.types import ARTIFACT, MODEL
from operad_studio.blocks.values import Model, as_artifact

LogSink = Callable[[str], None]


class ArtifactLoadConfig(BaseModel):
    artifact_id: str = Field(
        min_length=1,
        description="Id of a stored artifact from an earlier run.",
    )
    expected_kind: str = Field(
        default="",
        description="Optional expected artifact kind; rejected if it does not match.",
    )


class ModelLoadConfig(BaseModel):
    expected_kind: str = Field(
        default="sklearn.model",
        description="Expected artifact kind for the pickled estimator or transformer.",
    )


ARTIFACT_LOAD = BlockDefinition.from_config_model(
    id="artifact.load",
    category="Artifacts",
    name="Load artifact",
    version="0.1.0",
    description="Reference a persisted artifact from an earlier run as a pipeline input.",
    config_model=ArtifactLoadConfig,
    outputs=(Port(name="artifact", data_type=ARTIFACT),),
)

MODEL_LOAD = BlockDefinition.from_config_model(
    id="model.load",
    category="Artifacts",
    name="Load model",
    version="0.1.0",
    description=(
        "Deserialize a persisted model or fitted transformer artifact into a Model. "
        "Artifacts are trusted local data: only load artifacts produced by your own studio."
    ),
    config_model=ModelLoadConfig,
    inputs=(Port(name="artifact", data_type=ARTIFACT),),
    outputs=(Port(name="model", data_type=MODEL),),
)

ARTIFACT_BLOCKS: tuple[BlockDefinition, ...] = (ARTIFACT_LOAD, MODEL_LOAD)


def run_artifact_load(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Resolve a persisted artifact by id and emit its ArtifactRef."""
    settings = ArtifactLoadConfig.model_validate(config)
    artifact_id = settings.artifact_id.strip()
    if not artifact_id:
        raise ValueError("artifact_id cannot be blank")
    metadata = context.get_artifact_metadata(artifact_id)
    if settings.expected_kind and metadata.kind != settings.expected_kind:
        raise ValueError(
            f"expected artifact kind {settings.expected_kind!r}, got {metadata.kind!r}"
        )
    log(f"resolved artifact {metadata.id} ({metadata.kind})")
    return {"artifact": ArtifactRef(id=metadata.id)}


def run_model_load(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: LogSink,
) -> Mapping[str, Any]:
    """Load a persisted pickled estimator or transformer from an ArtifactRef."""
    settings = ModelLoadConfig.model_validate(config)
    ref = as_artifact(inputs["artifact"])
    metadata = context.get_artifact_metadata(ref)
    if settings.expected_kind and metadata.kind != settings.expected_kind:
        raise ValueError(
            f"expected artifact kind {settings.expected_kind!r}, got {metadata.kind!r}"
        )
    data = context.read_artifact(ref)
    estimator = pickle.loads(data)
    # Validate that deserialized estimator has expected predictive or transformation interface
    if not (hasattr(estimator, "predict") or hasattr(estimator, "transform")):
        kind_name = type(estimator).__name__
        raise TypeError(f"deserialized object {kind_name!r} is not an estimator or transformer")
    log(f"loaded {type(estimator).__name__} from artifact {ref.id}")
    return {"model": Model(estimator, artifact=ref)}


ARTIFACT_RUNNERS: dict[str, BlockRunnerLike] = {
    "artifact.load": run_artifact_load,
    "model.load": run_model_load,
}
