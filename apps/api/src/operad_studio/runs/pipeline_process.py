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

Cold-starting a worker costs as much as importing every block library, which on
a first-class machine is ten seconds or more before the first event is written.
On platforms with ``forkserver`` the worker is forked from a server process that
preloads the block and pipeline packages, so only the first worker pays that
cost; the rest start in about a second. ``prime_worker_process()`` pays it once
at application startup so a user never waits for it.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from multiprocessing import get_all_start_methods, get_context
from multiprocessing.process import BaseProcess
from multiprocessing.queues import Queue
from pathlib import Path
from queue import Empty
from traceback import format_exception
from typing import TYPE_CHECKING, Any

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry, builtin_runner_registry
from operad_studio.pipelines.executor import PipelineExecutor
from operad_studio.pipelines.models import WiredPipeline
from operad_studio.runs.recorder import RunRecorder
from operad_studio.status import RunStatus

if TYPE_CHECKING:
    from operad_studio.api.run_store import RunStore
    from operad_studio.runs.snapshots import RunInput

_NATIVE_THREAD_VARS = (
    "OMP_NUM_THREADS",
    "OMP_THREAD_LIMIT",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "NUMEXPR_MAX_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


def limit_native_threads() -> None:
    """Cap native thread pools before numerical libraries load in a worker."""
    for name in _NATIVE_THREAD_VARS:
        os.environ[name] = "1"


class PipelineCancelled(Exception):
    """The pipeline's process was terminated because its run was cancelled."""


class PipelineWorkerError(RuntimeError):
    """A Python exception reported by the child before it exited."""

    def __init__(self, message: str, traceback_text: str) -> None:
        super().__init__(message)
        self.traceback_text = traceback_text


@dataclass(frozen=True, slots=True)
class PipelineProcessSpec:
    """Picklable description of one run, rebuilt inside the worker process."""

    run_id: str
    pipeline: WiredPipeline
    project_id: str | None = None
    data_root: Path | None = None
    artifact_root: Path | None = None
    registry_factory: Callable[[], BlockRunnerRegistry] = builtin_runner_registry
    max_block_workers: int = 1
    record_inputs: bool = False
    expected_inputs: tuple[RunInput, ...] | None = None

    def context(self, store: RunStore | None = None) -> BlockContext:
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
            record_input=(
                store.input_recorder(self.run_id, self.expected_inputs)
                if store is not None and self.record_inputs
                else None
            ),
        )


def _run_pipeline(queue: Queue[dict[str, Any]], spec: PipelineProcessSpec) -> None:
    """Child entry point: execute the run and report only its final status."""
    try:
        limit_native_threads()
        import torch

        from operad_studio.api.run_store import RunStore

        torch.set_num_threads(1)
        torch.set_num_interop_threads(1)
        store = RunStore()
        recorder = RunRecorder(run_id=spec.run_id)
        recorder.subscribe(store.observer(recorder))
        executor = PipelineExecutor(
            spec.registry_factory(),
            max_block_workers=spec.max_block_workers,
        )
        try:
            result = executor.run(spec.pipeline, recorder=recorder, context=spec.context(store))
        finally:
            executor.close()
        queue.put({"status": result.status.value})
    except Exception as error:  # the parent finalizes a crashed run
        queue.put(
            {
                "error": f"{type(error).__name__}: {error}",
                "traceback": "".join(format_exception(error)).rstrip(),
            }
        )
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
        self.process.join()
        if "error" in self._result:
            raise PipelineWorkerError(self._result["error"], self._result["traceback"])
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
                self.process.join()
        return True


_PRELOAD = (
    "operad_studio.blocks",
    "operad_studio.pipelines",
)
"""Modules the forkserver imports once so every worker starts warm.

They are the expensive imports: the block packages pull in torch, scikit-learn,
pandas and matplotlib. They deliberately exclude anything that opens a
database engine, so a worker forks with no inherited connection; the child
imports its own stores as it runs.
"""

_PRIME_TIMEOUT = 120.0


def _worker_context():
    """Return the process context used to start pipeline workers.

    ``forkserver`` forks from a process that has already imported the heavy
    block libraries, which turns a ten-second cold start into about 0.1 s. It
    is unavailable on Windows, where ``spawn`` is the only option.
    """
    if "forkserver" in get_all_start_methods():
        context = get_context("forkserver")
        context.set_forkserver_preload(list(_PRELOAD))
        return context
    return get_context("spawn")


def _prime_worker() -> None:
    """Child body for :func:`prime_worker_process`: pay the import cost."""
    limit_native_threads()
    from operad_studio.blocks import builtin_runner_registry

    builtin_runner_registry()


def prime_worker_process() -> None:
    """Warm the worker machinery so the first real run starts promptly.

    With ``forkserver`` this starts the server and one throwaway worker, so the
    preload is paid once here instead of on a user's first run. With ``spawn`` it
    only warms the OS file cache for the block libraries. Priming is an
    optimization: any failure is ignored rather than blocking startup.
    """
    try:
        limit_native_threads()
        context = _worker_context()
        queue: Queue[Any] = context.Queue()
        process = context.Process(target=_prime_worker, name="pipeline-prime", daemon=True)
        process.start()
        process.join(timeout=_PRIME_TIMEOUT)
        if process.is_alive():
            process.terminate()
            process.join(timeout=1)
        queue.close()
    except Exception:
        pass


def start_pipeline(spec: PipelineProcessSpec) -> PipelineProcessCall:
    """Spawn a worker for ``spec`` and return its cancelable handle."""
    limit_native_threads()
    context = _worker_context()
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
