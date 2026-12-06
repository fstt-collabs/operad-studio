"""Expected results for saved showcase pipelines."""

from dataclasses import dataclass

from operad_studio.pipelines.errors import PipelineDefinitionError
from operad_studio.pipelines.models import PipelineDefinition
from operad_studio.status import RunStatus

ArtifactOutput = tuple[str, str]  # Block instance ID and artifact kind.


@dataclass(frozen=True)
class Example:
    definition: PipelineDefinition
    status: RunStatus | None = RunStatus.SUCCEEDED
    invalid: type[PipelineDefinitionError] | None = None
    error_contains: str | None = None
    artifacts: tuple[ArtifactOutput, ...] = ()
    exports: tuple[str, ...] = ()
