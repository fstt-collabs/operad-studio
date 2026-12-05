"""The definition, block versions, and external inputs used by a run."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from operad_studio.pipelines.models import PipelineDefinition

InputKind = Literal["data_file", "artifact"]


class RunInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: InputKind
    id: str
    checksum: str | None


class RunSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    definition: PipelineDefinition
    block_versions: dict[str, str]
    inputs: tuple[RunInput, ...] = ()
