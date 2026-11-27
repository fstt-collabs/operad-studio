"""Run status values shared by pipeline models and observability.

Lives at the package root so importing run events in a spawned child never
pulls in the pipeline package's executor, which would form an import cycle.
"""

from __future__ import annotations

from enum import StrEnum


class RunStatus(StrEnum):
    """State of a block or a whole pipeline run.

    ``PENDING`` and ``RUNNING`` describe progress; the other values are
    outcomes. Results only ever carry an outcome. ``CANCELLED`` is set when a
    run is stopped deliberately; remaining blocks are still ``SKIPPED``.
    """

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
