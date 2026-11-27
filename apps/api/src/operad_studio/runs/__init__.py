"""Observability for pipeline runs: events, logs, and records.

A recorder folds events into immutable snapshots and fans them out to observers.
The run supervisor persists those events in SQLite and serves them over HTTP;
blocks emit through the same recorder from worker threads and processes.
"""

from operad_studio.runs.events import (
    BlockFailed,
    BlockSkipped,
    BlockStarted,
    BlockSucceeded,
    LogEmitted,
    RunEvent,
    RunEventBase,
    RunFinished,
    RunStarted,
)
from operad_studio.runs.models import BlockRunRecord, LogEntry, RunRecord
from operad_studio.runs.recorder import (
    LogSink,
    RunObserver,
    RunRecorder,
    new_run_id,
)

__all__ = [
    "BlockFailed",
    "BlockRunRecord",
    "BlockSkipped",
    "BlockStarted",
    "BlockSucceeded",
    "LogEmitted",
    "LogEntry",
    "LogSink",
    "RunEvent",
    "RunEventBase",
    "RunFinished",
    "RunObserver",
    "RunRecord",
    "RunRecorder",
    "RunStarted",
    "new_run_id",
]
