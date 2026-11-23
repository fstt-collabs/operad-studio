"""Run pipelines off the request thread and keep track of them.

The executor itself stays synchronous (#2). A supervisor submits each run to a
small thread pool, gives it a recorder wired to the database, and keeps a
cancellation event per run. Cancellation is cooperative: a worker checks the
event between blocks through the executor's ``should_cancel`` callback, so a
runner that is already executing is allowed to finish.
"""

from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace

from operad_studio.api.run_store import RunStore
from operad_studio.blocks.context import BlockContext
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.models import WiredPipeline
from operad_studio.runs.models import RunRecord
from operad_studio.runs.recorder import RunRecorder, new_run_id


@dataclass(frozen=True)
class _ActiveRun:
    """The cancellation handle and worker future for one in-flight run."""

    cancel: threading.Event
    future: Future[None]


class RunSupervisor:
    """Start, cancel, and inspect background pipeline runs.

    Runs are independent: several can be in flight at once, up to the pool
    size, and cancelling one never affects another. State that has to outlive a
    process restart lives in the store; this object only tracks which run ids
    are currently backed by a worker.
    """

    def __init__(
        self,
        *,
        executor: PipelineExecutor,
        store: RunStore,
        context: BlockContext | None = None,
        max_workers: int = 4,
    ) -> None:
        self._executor = executor
        self._store = store
        self._context = context
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="run-worker")
        self._lock = threading.Lock()
        self._active: dict[str, _ActiveRun] = {}

    @property
    def store(self) -> RunStore:
        """The store backing this supervisor, for reading run state."""
        return self._store

    def start(self, pipeline: WiredPipeline, *, project_id: str | None = None) -> str:
        """Persist and start a run, returning its id immediately.

        ``project_id`` links the run to the project that owns the pipeline when
        the run came from a stored definition.
        """
        run_id = new_run_id()
        self._store.create_run(
            run_id, pipeline.name, (step.id for step in pipeline.steps), project_id=project_id
        )

        cancel = threading.Event()
        recorder = RunRecorder(run_id=run_id)
        recorder.subscribe(self._store.observer(recorder))
        context = (
            replace(
                self._context,
                run_id=run_id,
                project_id=project_id or self._context.project_id,
            )
            if self._context is not None
            else None
        )
        future = self._pool.submit(self._execute, pipeline, recorder, cancel, context)
        with self._lock:
            self._active[run_id] = _ActiveRun(cancel=cancel, future=future)
        future.add_done_callback(lambda _: self._forget(run_id))
        return run_id

    def cancel(self, run_id: str) -> bool:
        """Request cancellation of an in-flight run.

        Returns false for an unknown or already finished run. The run reaches
        the ``cancelled`` state once the worker reaches its next block boundary.
        """
        with self._lock:
            active = self._active.get(run_id)
            if active is None or active.future.done():
                return False
            active.cancel.set()
            return True

    def get(self, run_id: str) -> RunRecord | None:
        """Return the stored record for one run, if it exists."""
        return self._store.get(run_id)

    def shutdown(self, *, wait: bool = False) -> None:
        """Request cancellation of all active runs and stop accepting new ones."""
        with self._lock:
            for active in self._active.values():
                active.cancel.set()
        self._pool.shutdown(wait=wait)

    def _execute(
        self,
        pipeline: WiredPipeline,
        recorder: RunRecorder,
        cancel: threading.Event,
        context: BlockContext | None,
    ) -> None:
        self._executor.run(
            pipeline, recorder=recorder, should_cancel=cancel.is_set, context=context
        )

    def _forget(self, run_id: str) -> None:
        with self._lock:
            self._active.pop(run_id, None)
