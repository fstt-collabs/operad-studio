"""The graph, block versions, and input identities needed to replay a run."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict

from operad_studio.pipelines.models import PipelineDefinition, WiredPipeline

InputKind = Literal["data_file", "artifact"]


class SnapshotInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: InputKind
    id: str
    block: str
    checksum: str | None


class RunSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    definition: PipelineDefinition
    block_versions: dict[str, str]
    inputs: tuple[SnapshotInput, ...] = ()

    @classmethod
    def capture(cls, definition: PipelineDefinition, pipeline: WiredPipeline) -> Self:
        return cls(
            definition=definition,
            block_versions={step.definition.id: step.definition.version for step in pipeline.steps},
        )
