"""Pydantic API contracts."""

from datetime import datetime

from pydantic import BaseModel

from operad_studio.pipelines.models import PipelineDefinition, RunStatus
from operad_studio.runs.events import RunEvent
from operad_studio.runs.models import BlockRunRecord, LogEntry


class Health(BaseModel):
    status: str
    env: str
    version: str
    database: str


class StartRunRequest(BaseModel):
    # NOTE: Accepting a whole definition is provisional. Once projects and
    # pipelines are persisted in the database, this should reference a stored
    # pipeline instead of carrying its definition.
    pipeline: PipelineDefinition


class StartedRun(BaseModel):
    run_id: str
    status: RunStatus


class RunSummary(BaseModel):
    id: str
    pipeline: str
    status: RunStatus
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunDetail(RunSummary):
    blocks: tuple[BlockRunRecord, ...] = ()
    logs: tuple[LogEntry, ...] = ()
    events: tuple[RunEvent, ...] = ()
