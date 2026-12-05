"""Turn run events into records and fan them out to observers."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from operad_studio.issues import ValidationIssue
from operad_studio.runs.events import (
    BlockFailed,
    BlockSkipped,
    BlockStarted,
    BlockSucceeded,
    LogEmitted,
    RunEvent,
    RunFinished,
    RunStarted,
)
from operad_studio.runs.models import BlockRunRecord, LogEntry, RunRecord
from operad_studio.status import RunStatus

LogSink = Callable[[str], None]
"""Callback a runner calls to emit one log line for its block."""

RunObserver = Callable[[RunEvent], None]
"""Consumer of run events, called inline as each event is emitted."""


def new_run_id() -> str:
    """Return a random id that identifies one run."""
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(UTC)


class RunRecorder:
    """Collect progress events into a record and notify observers.

    This is the only place that turns executor events into state. ``record``
    always returns the latest immutable snapshot, so an observer can read
    progress while a run is in flight. Like the registries, a recorder holds no
    global state: create one and pass it to the executor.
    """

    def __init__(self, *, run_id: str | None = None, observers: Iterable[RunObserver] = ()) -> None:
        self._run_id = run_id if run_id is not None else new_run_id()
        self._observers = list(observers)
        self._record = RunRecord(id=self._run_id)
        self._lock = threading.Lock()

    @property
    def run_id(self) -> str:
        """Id of the run this recorder is collecting."""
        return self._run_id

    @property
    def record(self) -> RunRecord:
        """The latest snapshot of the run."""
        return self._record

    def subscribe(self, observer: RunObserver) -> None:
        """Add an observer called for every event emitted from now on."""
        self._observers.append(observer)

    def start_run(self, pipeline: str, blocks: Iterable[str]) -> None:
        """Begin a run with one pending block record per block instance."""
        at = _now()
        block_ids = tuple(blocks)
        self._publish(
            RunStarted(run_id=self._run_id, at=at, pipeline=pipeline, blocks=block_ids),
            lambda _: {
                "pipeline": pipeline,
                "status": RunStatus.RUNNING,
                "started_at": at,
                "blocks": tuple(BlockRunRecord(block=block) for block in block_ids),
            },
        )

    def start_block(self, block: str) -> None:
        """Mark a block as running."""
        at = _now()
        self._publish(
            BlockStarted(run_id=self._run_id, at=at, block=block),
            lambda record: {
                "blocks": self._with_block(record, block, status=RunStatus.RUNNING, started_at=at)
            },
        )

    def log(self, message: str, *, block: str | None = None) -> None:
        """Add a log line to a block, or to the run when ``block`` is omitted."""
        at = _now()
        entry = LogEntry(at=at, message=message, block=block)

        def updates(record: RunRecord) -> dict[str, Any]:
            if block is None:
                return {"logs": (*record.logs, entry)}
            logs = (*record.block(block).logs, entry)
            return {"blocks": self._with_block(record, block, logs=logs)}

        self._publish(
            LogEmitted(run_id=self._run_id, at=at, message=message, block=block),
            updates,
        )

    def logger(self, *, block: str) -> LogSink:
        """Return a log callback bound to one block, for a runner to call."""
        return lambda message: self.log(message, block=block)

    def finish_block(
        self,
        block: str,
        *,
        status: RunStatus,
        outputs: dict[str, Any] | None = None,
        error: str | None = None,
        issue: ValidationIssue | None = None,
    ) -> None:
        """Record a block outcome and emit the matching event."""
        at = _now()
        produced = outputs or {}
        if status is RunStatus.SUCCEEDED:
            event: RunEvent = BlockSucceeded(
                run_id=self._run_id, at=at, block=block, outputs=produced
            )
        elif status is RunStatus.FAILED:
            event = BlockFailed(
                run_id=self._run_id, at=at, block=block, error=error or "", issue=issue
            )
        elif status in (RunStatus.SKIPPED, RunStatus.CANCELLED):
            # A cancelled block is recorded with the same event as a skipped
            # one; its status and error distinguish it in the run record.
            event = BlockSkipped(run_id=self._run_id, at=at, block=block, reason=error or "")
        else:
            raise ValueError(f"cannot finish block {block!r} with status {status}")
        self._publish(
            event,
            lambda record: {
                "blocks": self._with_block(
                    record,
                    block,
                    status=status,
                    finished_at=at,
                    outputs=produced,
                    error=error,
                    issue=issue if status is RunStatus.FAILED else None,
                )
            },
        )

    def finish_run(self, status: RunStatus) -> None:
        """End the run with its overall status."""
        at = _now()
        self._publish(
            RunFinished(run_id=self._run_id, at=at, status=status),
            lambda _: {"status": status, "finished_at": at},
        )

    @staticmethod
    def _with_block(record: RunRecord, block: str, **updates: Any) -> tuple[BlockRunRecord, ...]:
        """Return block records with one record replaced by an updated copy."""
        changed = record.block(block).model_copy(update=updates)
        return tuple(changed if item.block == block else item for item in record.blocks)

    def _publish(self, event: RunEvent, updates: Callable[[RunRecord], dict[str, Any]]) -> None:
        """Apply a snapshot update, then notify observers in subscription order.

        Parallel blocks emit events from several threads. The whole
        read-modify-write happens under the lock: computing ``updates`` from a
        snapshot taken before the lock would let a later publish overwrite a
        concurrent log or block outcome with stale data.
        """
        with self._lock:
            self._record = self._record.model_copy(update=updates(self._record))
            for observer in self._observers:
                observer(event)
