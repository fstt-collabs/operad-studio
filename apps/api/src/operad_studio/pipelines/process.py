"""Subprocess execution for blocks declared as heavy.

A worker process gives CPU-bound runners a real CPU (and an isolated crash
domain) instead of competing with the API's event loop for the GIL. Runners are
module-level callables, so they can be pickled to a spawned worker; the block
context travels as a small :class:`BlockProcessSpec` and is rebuilt there.

Each block gets its own process handle so a run can terminate a block that is
already running. A misconfigured trainer cannot hold the run hostage: cancelling
the run kills its workers, and a startup sweep cleans up anything they left
behind.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from multiprocessing import get_context
from multiprocessing.process import BaseProcess
from multiprocessing.queues import Queue
from queue import Empty
from typing import Any, cast

from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.context import BlockProcessSpec
from operad_studio.blocks.contracts import BlockRunnerLike
from operad_studio.pipelines.handoff import unpack

_NATIVE_THREAD_VARS = (
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


class BlockCancelled(Exception):
    """A block's worker was terminated because its run was cancelled."""


def limit_native_threads() -> None:
    """Keep BLAS/OpenMP from oversubscribing CPUs inside worker processes.

    Set before a process starts so native libraries read the capped values on
    load. Each block already gets its own worker, so wide DAG parallelism
    should not multiply into hundreds of native threads.
    """
    for name in _NATIVE_THREAD_VARS:
        os.environ.setdefault(name, "1")


def run_block_in_process(
    runner: BlockRunnerLike,
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    spec: BlockProcessSpec | None,
    wants_log: bool,
    wants_context: bool,
) -> dict[str, Any]:
    """Call one runner in a worker and return its outputs and collected logs."""
    messages: list[str] = []
    context = spec.restore() if spec is not None else None
    handoff = (
        ArtifactStore(root=spec.handoff_root)
        if spec is not None and spec.handoff_root is not None
        else None
    )
    restored_inputs = {name: unpack(value, artifacts=handoff) for name, value in inputs.items()}
    kwargs: dict[str, Any] = {"config": config, "inputs": restored_inputs}
    if wants_log:
        kwargs["log"] = messages.append
    if wants_context:
        kwargs["context"] = context
    produced = cast(Callable[..., Mapping[str, Any]], runner)(**kwargs)
    return {"outputs": dict(produced), "logs": messages}


def _worker(
    queue: Queue[dict[str, Any]],
    runner: BlockRunnerLike,
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    spec: BlockProcessSpec | None,
    wants_log: bool,
    wants_context: bool,
) -> None:
    """Run one block and send its outcome back to the parent."""
    try:
        result = run_block_in_process(
            runner,
            config=config,
            inputs=inputs,
            spec=spec,
            wants_log=wants_log,
            wants_context=wants_context,
        )
        queue.put({"ok": True, **result})
    except Exception as error:  # the type is preserved in the message
        queue.put({"ok": False, "error": f"{type(error).__name__}: {error}"})
    finally:
        queue.close()
        queue.join_thread()


@dataclass(slots=True)
class ProcessBlockCall:
    """A running block process that can be cancelled individually."""

    block_id: str
    process: BaseProcess
    queue: Queue[dict[str, Any]]
    _release: Callable[[], None]
    _result: dict[str, Any] | None = field(default=None, init=False)
    _cancelled: bool = field(default=False, init=False)
    _released: bool = field(default=False, init=False)

    def result(self) -> dict[str, Any]:
        """Wait for the worker, or raise if it was cancelled first."""
        if self._cancelled:
            raise BlockCancelled(self.block_id)
        if self._result is None:
            while not self._cancelled:
                try:
                    self._result = self.queue.get(timeout=0.1)
                    break
                except Empty:
                    if self._cancelled:
                        break
                    if not self.process.is_alive():
                        raise RuntimeError(f"block process for {self.block_id!r} exited") from None
            if self._cancelled or self._result is None:
                raise BlockCancelled(self.block_id)
            self.process.join(timeout=1)
        self._release_slot()
        if not self._result["ok"]:
            raise RuntimeError(self._result["error"])
        return self._result

    def cancel(self) -> None:
        """Terminate the worker; a running native call cannot stop itself."""
        if self._cancelled:
            return
        self._cancelled = True
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(timeout=2)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=2)
        self._release_slot()

    def _release_slot(self) -> None:
        if not self._released:
            self._released = True
            self._release()


class ProcessBlockLauncher:
    """Start one cancelable worker process per heavy block, with a concurrency cap."""

    def __init__(self, max_workers: int = 2) -> None:
        self._ctx = get_context("spawn")
        self._slots = threading.BoundedSemaphore(max_workers)
        self._calls: list[ProcessBlockCall] = []
        self._lock = threading.Lock()

    def start(
        self,
        block_id: str,
        runner: BlockRunnerLike,
        *,
        config: Mapping[str, Any],
        inputs: Mapping[str, Any],
        spec: BlockProcessSpec | None,
        wants_log: bool,
        wants_context: bool,
    ) -> ProcessBlockCall:
        """Start a worker and return its handle."""
        limit_native_threads()
        self._slots.acquire()
        queue: Queue[dict[str, Any]] = self._ctx.Queue()
        process = self._ctx.Process(
            target=_worker,
            args=(queue, runner),
            kwargs={
                "config": config,
                "inputs": inputs,
                "spec": spec,
                "wants_log": wants_log,
                "wants_context": wants_context,
            },
            name=f"block-{block_id}",
        )
        call = ProcessBlockCall(block_id, process, queue, self._slots.release)
        with self._lock:
            self._calls.append(call)
        try:
            process.start()
        except Exception:
            call.cancel()
            with self._lock:
                self._calls.remove(call)
            raise
        return call

    def close(self) -> None:
        """Terminate every worker still running when the executor shuts down."""
        with self._lock:
            calls = tuple(self._calls)
        for call in calls:
            call.cancel()
