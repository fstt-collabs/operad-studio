"""Immutable snapshots of a run, its blocks, and their logs."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from operad_studio.issues import ValidationIssue
from operad_studio.status import RunStatus


class LogEntry(BaseModel):
    """One log line emitted during a run."""

    model_config = ConfigDict(frozen=True)

    at: datetime
    message: str = Field(min_length=1)
    block: str | None = None
    """Block instance that emitted the line, or ``None`` for a run-level line."""


class BlockRunRecord(BaseModel):
    """Observed state of one block instance in one run."""

    model_config = ConfigDict(frozen=True)

    block: str
    status: RunStatus = RunStatus.PENDING
    started_at: datetime | None = None
    finished_at: datetime | None = None
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    issue: ValidationIssue | None = None
    logs: tuple[LogEntry, ...] = ()

    @property
    def duration(self) -> timedelta | None:
        """Time spent running the block, if it started and finished."""
        if self.started_at is None or self.finished_at is None:
            return None
        return self.finished_at - self.started_at


class RunRecord(BaseModel):
    """Snapshot of one run: overall state, block records, and run-level logs."""

    model_config = ConfigDict(frozen=True)

    id: str
    pipeline: str = ""
    pipeline_id: str | None = None
    project_id: str | None = None
    status: RunStatus = RunStatus.PENDING
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    artifacts_pinned: bool = False
    issue: ValidationIssue | None = None
    blocks: tuple[BlockRunRecord, ...] = ()
    logs: tuple[LogEntry, ...] = ()

    @property
    def duration(self) -> timedelta | None:
        """Time from the start to the end of the run, if both are known."""
        if self.started_at is None or self.finished_at is None:
            return None
        return self.finished_at - self.started_at

    def block(self, block: str) -> BlockRunRecord:
        """Return the record for one block instance."""
        for record in self.blocks:
            if record.block == block:
                return record
        raise KeyError(f"no record for block {block!r}")
