"""Pydantic API contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Base64Bytes, BaseModel, Field, field_validator, model_validator

from operad_studio.issues import ValidationIssue
from operad_studio.pipelines.models import BlockInstance, Link, PipelineDefinition, RunStatus
from operad_studio.runs.events import RunEvent
from operad_studio.runs.models import BlockRunRecord, LogEntry


class Health(BaseModel):
    status: str
    env: str
    version: str
    database: str


MCP_BRIDGE_PROTOCOL = 2
MCP_RECENT_SECONDS = 8


class McpBridgeStatus(BaseModel):
    protocol: int = MCP_BRIDGE_PROTOCOL
    read_only: int
    write: int
    destructive: int
    active: int = 0
    recent: int = 0


class RuntimeSettings(BaseModel):
    max_run_workers: int = Field(ge=1)
    max_block_workers: int = Field(default=1, ge=1, le=32)
    theme: Literal["system", "light", "dark"] = "system"
    edge_style: Literal["orthogonal", "bezier"] = "orthogonal"
    pipeline_switch_view: Literal["fit", "keep"] = "fit"


class ProjectInfo(BaseModel):
    id: str
    name: str
    created_at: datetime


class ProjectSummary(ProjectInfo):
    """Project metadata for a list view, with counts and recent activity."""

    pipeline_count: int = 0
    data_file_count: int = 0
    run_count: int = 0
    modified_at: datetime
    last_activity_at: datetime


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("name cannot be blank")
        return name


class RenameProjectRequest(CreateProjectRequest):
    """A new name for an existing project."""


class PipelineInfo(BaseModel):
    id: str
    project_id: str
    name: str
    created_at: datetime
    updated_at: datetime


class PipelineDetail(PipelineInfo):
    definition: PipelineDefinition


class ValidatePipelineRequest(BaseModel):
    """A draft graph; empty names and empty block lists are reported as issues."""

    name: str = ""
    blocks: list[BlockInstance] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)


class CreatePipelineRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    definition: PipelineDefinition

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("name cannot be blank")
        return name


class DataFileInfo(BaseModel):
    id: str
    project_id: str
    name: str
    size: int
    checksum: str
    created_at: datetime


class CreateDataFileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content: Base64Bytes

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("name cannot be blank")
        return name


class StartRunRequest(BaseModel):
    """A stored pipeline to run, or an unsaved definition to run in place.

    Exactly one of ``pipeline_id`` and ``definition`` is required. A stored id
    inherits its project from the pipeline; an inline definition may name the
    project whose files and artifacts it reads, so a draft run behaves like a
    saved one without being stored. ``draft_pipeline_id`` optionally links
    that run to its saved pipeline without changing what executes.
    """

    pipeline_id: str | None = None
    definition: PipelineDefinition | None = None
    project_id: str | None = None
    draft_pipeline_id: str | None = None

    @model_validator(mode="after")
    def _exactly_one_source(self) -> StartRunRequest:
        if (self.pipeline_id is None) == (self.definition is None):
            raise ValueError("provide exactly one of pipeline_id or definition")
        if self.draft_pipeline_id is not None and self.definition is None:
            raise ValueError("draft_pipeline_id requires an inline definition")
        return self


class StartedRun(BaseModel):
    run_id: str
    status: RunStatus


class RunSummary(BaseModel):
    id: str
    pipeline: str
    pipeline_id: str | None = None
    status: RunStatus
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    artifacts_pinned: bool = False


class RunDetail(RunSummary):
    issue: ValidationIssue | None = None
    blocks: tuple[BlockRunRecord, ...] = ()
    logs: tuple[LogEntry, ...] = ()
    events: tuple[RunEvent, ...] = ()


class RunEventEntry(BaseModel):
    seq: int
    event: RunEvent


class RunEventPage(BaseModel):
    items: list[RunEventEntry]
    next_cursor: int
    has_more: bool


class ArtifactInfo(BaseModel):
    id: str
    kind: str
    size: int
    checksum: str
    block: str
    run_id: str | None = None
    filename: str | None = None
    pinned: bool = False
    pruned_at: datetime | None = None


class ArtifactPinRequest(BaseModel):
    pinned: bool


class ArtifactCleanupPreview(BaseModel):
    count: int
    bytes: int
    token: str


class ArtifactCleanupRequest(BaseModel):
    keep: int = Field(default=5, ge=1, le=1000)
    token: str = Field(pattern=r"^[0-9a-f]{64}$")


class ProjectContext(BaseModel):
    """Everything a frontend needs to open a project screen."""

    project: ProjectInfo
    pipelines: list[PipelineInfo] = Field(default_factory=list)
    data_files: list[DataFileInfo] = Field(default_factory=list)
    runs: list[RunSummary] = Field(default_factory=list)
    artifacts: list[ArtifactInfo] = Field(default_factory=list)
