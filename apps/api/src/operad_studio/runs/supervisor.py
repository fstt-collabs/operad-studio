"""Start, cancel, and inspect background pipeline runs.

Each run executes in its own spawned process, so cancelling is a hard kill
rather than a request a runner may choose to honour. The supervisor keeps a
thin waiting thread per run, capped by ``max_workers``; the heavy work and any
block threads live in the child. A killed child cannot finalize its own rows,
so the parent does that before ``cancel`` returns.

``isolate=False`` keeps the older in-process path for custom runners that
cannot be imported in a spawned child (for example lambdas in tests).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from traceback import format_exception

from operad_studio.api.db import SessionLocal
from operad_studio.api.run_store import RunStore
from operad_studio.artifacts.cleanup import discard_run_artifacts
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry, builtin_runner_registry
from operad_studio.paths import get_paths
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.models import PipelineDefinition, WiredPipeline
from operad_studio.runs.models import RunRecord
from operad_studio.runs.pids import remove as remove_pid
from operad_studio.runs.pids import write as write_pid
from operad_studio.runs.pipeline_process import (
    PipelineCancelled,
    PipelineProcessCall,
    PipelineProcessSpec,
    PipelineWorkerError,
    start_pipeline,
)
from operad_studio.runs.recorder import RunRecorder, new_run_id
from operad_studio.runs.snapshots import RunInput, RunSnapshot
from operad_studio.status import RunStatus


@dataclass(frozen=True)
class _ActiveRun:
    """The handles needed to cancel and reap one in-flight run."""

    future: Future[None]
    call: PipelineProcessCall | None = None
    cancel: threading.Event | None = None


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
        max_block_workers: int = 4,
        isolate: bool = True,
        registry_factory: Callable[[], BlockRunnerRegistry] = builtin_runner_registry,
    ) -> None:
        self._executor = executor
        self._store = store
        self._context = context
        self._max_block_workers = max_block_workers
        self._isolate = isolate
        self._registry_factory = registry_factory
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="run-worker")
        self._lock = threading.Lock()
        self._active: dict[str, _ActiveRun] = {}

    @property
    def store(self) -> RunStore:
        """The store backing this supervisor, for reading run state."""
        return self._store

    def start(
        self,
        pipeline: WiredPipeline,
        *,
        project_id: str | None = None,
        pipeline_id: str | None = None,
        definition: PipelineDefinition | None = None,
        expected_inputs: tuple[RunInput, ...] | None = None,
    ) -> str:
        """Persist and start a run, returning its id immediately.

        ``project_id`` links the run to the project that owns the pipeline when
        the run came from a stored definition.
        """
        run_id = new_run_id()
        snapshot = (
            None
            if definition is None
            else RunSnapshot(
                definition=definition,
                block_versions={step.id: step.definition.version for step in pipeline.steps},
            )
        )
        self._store.create_run(
            run_id,
            pipeline.name,
            (step.id for step in pipeline.steps),
            project_id=project_id,
            pipeline_id=pipeline_id,
            snapshot=snapshot,
        )
        project = project_id or (self._context.project_id if self._context is not None else None)

        if self._isolate:
            spec = PipelineProcessSpec(
                run_id=run_id,
                pipeline=pipeline,
                project_id=project,
                data_root=(
                    self._context.data_files.root
                    if self._context is not None and self._context.data_files is not None
                    else None
                ),
                artifact_root=(
                    self._context.artifacts.root
                    if self._context is not None and self._context.artifacts is not None
                    else None
                ),
                registry_factory=self._registry_factory,
                max_block_workers=self._max_block_workers,
                record_inputs=snapshot is not None,
                expected_inputs=expected_inputs,
            )
            try:
                call = start_pipeline(spec)
            except Exception as error:
                self._record_worker_failure(run_id, error)
                return run_id
            write_pid(run_id, call.pid)
            future = self._pool.submit(self._watch, run_id, call)
            active = _ActiveRun(future=future, call=call)
        else:
            cancel = threading.Event()
            recorder = RunRecorder(run_id=run_id)
            recorder.subscribe(self._store.observer(recorder))
            context = (
                replace(
                    self._context,
                    run_id=run_id,
                    project_id=project or self._context.project_id,
                    record_input=(
                        self._store.input_recorder(run_id, expected_inputs)
                        if snapshot is not None
                        else self._context.record_input
                    ),
                )
                if self._context is not None
                else None
            )
            future = self._pool.submit(self._execute, pipeline, recorder, cancel, context)
            active = _ActiveRun(future=future, cancel=cancel)

        with self._lock:
            self._active[run_id] = active
        future.add_done_callback(lambda _: self._forget(run_id))
        return run_id

    def cancel(self, run_id: str) -> bool:
        """Kill an in-flight run and finalize its status before returning.

        Returns false for an unknown or already finished run, or when another
        caller already requested cancellation. A watcher that finalizes the
        killed run first still counts as a successful cancellation here.
        """
        with self._lock:
            active = self._active.get(run_id)
            if active is None or active.future.done():
                return False
        record = self._store.get(run_id)
        if record is not None and record.status not in (RunStatus.PENDING, RunStatus.RUNNING):
            return False

        if active.call is not None:
            cancelled_here = active.call.cancel()
            remove_pid(run_id)
            # The watcher may finalize the killed run first. That still counts
            # as our cancellation if we requested the kill; a run that finished
            # on its own does not.
            finalized = self._store.finalize_cancelled(run_id)
            if finalized:
                self._discard_artifacts(run_id)
                return True
            if not cancelled_here:
                return False
            record = self._store.get(run_id)
            return record is not None and record.status is RunStatus.CANCELLED
        elif active.cancel is not None:
            active.cancel.set()
        return True

    def get(self, run_id: str) -> RunRecord | None:
        """Return the stored record for one run, if it exists."""
        return self._store.get(run_id)

    def shutdown(self, *, wait: bool = False) -> None:
        """Kill all active runs, finalize them, and stop accepting new ones."""
        with self._lock:
            actives = tuple(self._active.values())
        for active in actives:
            if active.call is not None:
                active.call.cancel()
                remove_pid(active.call.run_id)
                if self._store.finalize_cancelled(active.call.run_id):
                    self._discard_artifacts(active.call.run_id)
            elif active.cancel is not None:
                active.cancel.set()
        self._pool.shutdown(wait=wait)

    def _execute(
        self,
        pipeline: WiredPipeline,
        recorder: RunRecorder,
        cancel: threading.Event,
        context: BlockContext | None,
    ) -> None:
        try:
            self._executor.run(
                pipeline, recorder=recorder, should_cancel=cancel.is_set, context=context
            )
        except Exception as error:
            self._record_worker_failure(recorder.run_id, error)

    def _watch(self, run_id: str, call: PipelineProcessCall) -> None:
        """Wait for one worker and finalize the rows if it cannot do so itself."""
        try:
            call.result()
        except PipelineCancelled:
            self._store.finalize_cancelled(run_id)
            self._discard_artifacts(run_id)
        except Exception as error:
            self._record_worker_failure(run_id, error)
        finally:
            remove_pid(run_id)

    def _record_worker_failure(self, run_id: str, error: Exception) -> None:
        if isinstance(error, PipelineWorkerError):
            details = error.traceback_text
        else:
            details = "".join(format_exception(error)).rstrip()
        if self._store.finalize_failed(
            run_id, str(error) or type(error).__name__, log_message=details
        ):
            self._discard_artifacts(run_id)

    def _discard_artifacts(self, run_id: str) -> None:
        discard_run_artifacts(get_paths().artifacts, SessionLocal, run_id)

    def _forget(self, run_id: str) -> None:
        with self._lock:
            self._active.pop(run_id, None)
