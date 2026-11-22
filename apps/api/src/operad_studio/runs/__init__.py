"""In-process observability for pipeline runs: events, logs, and records.

Nothing here is persisted or served over HTTP. Database tables are a separate
concern, and background execution will build on these records later.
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
