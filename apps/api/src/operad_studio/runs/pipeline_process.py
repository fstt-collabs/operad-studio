"""Run a whole pipeline in a process that can be killed at any moment.

A pipeline owns threads for its independent blocks, but no Python thread can be
stopped safely and a runner cannot be interrupted mid-call, for example during
a fit. Isolating the run instead gives cancellation a single boundary: the
supervisor terminates this process and finalizes the run's status in the
parent. Cancellation therefore stops the pipeline, not an individual block;
whatever block is executing, even one stuck inside a native call, ends with the
process.

The child rebuilds its services from a small picklable spec and writes progress
straight to SQLite through a recorder, so killing it loses no events from blocks
that already finished. Spawned runners must be importable module-level callables;
``RunSupervisor(isolate=False)`` keeps the in-process path for custom runners.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from multiprocessing import get_context
from multiprocessing.process import BaseProcess
from multiprocessing.queues import Queue
from pathlib import Path
from queue import Empty
from typing import Any

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry, builtin_runner_registry
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.models import WiredPipeline
from operad_studio.runs.recorder import RunRecorder
from operad_studio.status import RunStatus

_NATIVE_THREAD_VARS = (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


def limit_native_threads() -> None:
    """Cap native thread pools before numerical libraries load in a worker."""
    for name in _NATIVE_THREAD_VARS:
        os.environ.setdefault(name, "1")


class PipelineCancelled(Exception):
    """The pipeline's process was terminated because its run was cancelled."""


@dataclass(frozen=True, slots=True)
class PipelineProcessSpec:
    """Picklable description of one run, rebuilt inside the worker process."""

    run_id: str
    pipeline: WiredPipeline
    project_id: str | None = None
    data_root: Path | None = None
    artifact_root: Path | None = None
    registry_factory: Callable[[], BlockRunnerRegistry] = builtin_runner_registry

    def context(self) -> BlockContext:
        """Rebuild the services a real block needs from their roots."""
        from operad_studio.api.data_file_store import DataFileStore
        from operad_studio.api.db import SessionLocal
        from operad_studio.artifacts.store import ArtifactStore

        return BlockContext(
            run_id=self.run_id,
            project_id=self.project_id,
            data_files=DataFileStore(root=self.data_root) if self.data_root is not None else None,
            artifacts=(
                ArtifactStore(root=self.artifact_root, session_factory=SessionLocal)
                if self.artifact_root is not None
                else None
            ),
        )


def _run_pipeline(queue: Queue[dict[str, Any]], spec: PipelineProcessSpec) -> None:
    """Child entry point: execute the run and report only its final status."""
    try:
        limit_native_threads()
        from operad_studio.api.run_store import RunStore

        recorder = RunRecorder(run_id=spec.run_id)
        recorder.subscribe(RunStore().observer(recorder))
        result = PipelineExecutor(spec.registry_factory()).run(
            spec.pipeline, recorder=recorder, context=spec.context()
        )
        queue.put({"status": result.status.value})
    except Exception as error:  # the parent finalizes a crashed run
        queue.put({"error": f"{type(error).__name__}: {error}"})
    finally:
        queue.close()
        queue.join_thread()


@dataclass(slots=True)
class PipelineProcessCall:
    """A running pipeline process the supervisor can terminate."""

    run_id: str
    process: BaseProcess
    queue: Queue[dict[str, Any]]
    _result: dict[str, Any] | None = field(default=None, init=False)
    _cancelled: bool = field(default=False, init=False)

    @property
    def pid(self) -> int | None:
        """Operating-system id of the worker, for restart reaping."""
        return self.process.pid

    def result(self) -> RunStatus:
        """Wait for a final status, or raise if this run was cancelled."""
        while not self._cancelled:
            try:
                self._result = self.queue.get(timeout=0.1)
                break
            except Empty:
                # cancel() may have stopped the process just now. Treat that
                # as a cancellation, not a crash the watcher must finalize.
                if self._cancelled:
                    break
                if not self.process.is_alive():
                    raise RuntimeError(
                        f"pipeline process for {self.run_id!r} exited with {self.process.exitcode}"
                    ) from None
        if self._cancelled or self._result is None:
            raise PipelineCancelled(self.run_id)
        self.process.join(timeout=1)
        if "error" in self._result:
            raise RuntimeError(self._result["error"])
        return RunStatus(self._result["status"])

    def cancel(self) -> bool:
        """Terminate this run's process; escalate to SIGKILL if it will not stop.

        Returns true for the first caller to request cancellation.
        """
        if self._cancelled:
            return False
        self._cancelled = True
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=1)
        return True


def start_pipeline(spec: PipelineProcessSpec) -> PipelineProcessCall:
    """Spawn a worker for ``spec`` and return its cancelable handle."""
    limit_native_threads()
    context = get_context("spawn")
    queue: Queue[dict[str, Any]] = context.Queue()
    process = context.Process(
        target=_run_pipeline,
        args=(queue, spec),
        name=f"pipeline-{spec.run_id}",
        daemon=True,
    )
    call = PipelineProcessCall(spec.run_id, process, queue)
    try:
        process.start()
    except Exception:
        queue.close()
        raise
    return call
