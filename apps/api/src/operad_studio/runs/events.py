"""Events emitted as a pipeline run progresses.

Every event carries the run id and a UTC timestamp, so an observer can show
progress as it happens instead of polling a record. Events are immutable
snapshots: they hold plain values, never references to a live record.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from operad_studio.issues import ValidationIssue
from operad_studio.status import RunStatus


class RunEventBase(BaseModel):
    """Fields shared by every run event."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    at: datetime


class RunStarted(RunEventBase):
    kind: Literal["run_started"] = "run_started"
    pipeline: str
    blocks: tuple[str, ...]


class BlockStarted(RunEventBase):
    kind: Literal["block_started"] = "block_started"
    block: str


class LogEmitted(RunEventBase):
    kind: Literal["log"] = "log"
    message: str
    block: str | None = None


class BlockSucceeded(RunEventBase):
    kind: Literal["block_succeeded"] = "block_succeeded"
    block: str
    outputs: dict[str, Any] = Field(default_factory=dict)


class BlockFailed(RunEventBase):
    kind: Literal["block_failed"] = "block_failed"
    block: str
    error: str
    issue: ValidationIssue | None = None


class BlockSkipped(RunEventBase):
    kind: Literal["block_skipped"] = "block_skipped"
    block: str
    reason: str


class RunFinished(RunEventBase):
    kind: Literal["run_finished"] = "run_finished"
    status: RunStatus
    issue: ValidationIssue | None = None


RunEvent = Annotated[
    RunStarted
    | BlockStarted
    | LogEmitted
    | BlockSucceeded
    | BlockFailed
    | BlockSkipped
    | RunFinished,
    Field(discriminator="kind"),
]
"""Union of the events a run can emit, discriminated by ``kind``."""
