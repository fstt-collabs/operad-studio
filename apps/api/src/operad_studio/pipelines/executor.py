"""Parallel, in-process execution of a validated pipeline DAG."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel

from operad_studio.artifacts.cleanup import STAGING_DIR
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry
from operad_studio.pipelines.handoff import pack
from operad_studio.pipelines.models import (
    BlockResult,
    PipelineRunResult,
    RunStatus,
    WiredBlock,
    WiredPipeline,
)
from operad_studio.pipelines.process import (
    BlockCancelled,
    ProcessBlockCall,
    ProcessBlockLauncher,
    limit_native_threads,
)
from operad_studio.runs.recorder import RunRecorder


class PipelineExecutor:
    """Run a wired pipeline, executing independent blocks concurrently.

    The executor resolves each input from the upstream block's outputs and calls
    the block's runner, collecting outputs for downstream blocks. Dependencies
    come from the wired inputs, so every block with no unfinished predecessors
    can run at once. Ordinary runners run in a bounded thread pool; blocks whose
    definition declares ``execution="process"`` run in a worker process instead
    so CPU-bound work cannot monopolise the API process.

    State stays local to one ``run`` call; registries and executors hold no
    global state. A runner failure is captured in that block's result and all
    of its transitive dependents are skipped. Independent branches keep going.
    """

    def __init__(
        self,
        runners: BlockRunnerRegistry,
        *,
        max_block_workers: int = 4,
        max_process_workers: int = 2,
    ) -> None:
        self._runners = runners
        self._max_process_workers = max_process_workers
        self._threads = ThreadPoolExecutor(
            max_workers=max_block_workers, thread_name_prefix="block-worker"
        )
        self._processes: ProcessBlockLauncher | None = None

    def close(self) -> None:
        """Stop accepting new block work and terminate any worker processes."""
        self._threads.shutdown(wait=False)
        if self._processes is not None:
            self._processes.close()

    def _launcher(self) -> ProcessBlockLauncher:
        """Create the process launcher on first use, with native thread caps set."""
        if self._processes is None:
            limit_native_threads()
            self._processes = ProcessBlockLauncher(max_workers=self._max_process_workers)
        return self._processes

    def run(
        self,
        pipeline: WiredPipeline,
        *,
        recorder: RunRecorder | None = None,
        should_cancel: Callable[[], bool] | None = None,
        context: BlockContext | None = None,
    ) -> PipelineRunResult:
        """Execute ``pipeline`` and report one result per wired block.

        Results follow ``pipeline.steps`` order even though blocks may finish in
        any order. ``should_cancel`` is checked while blocks are in flight and
        once after the last one finishes; when it returns true, no new blocks
        start and the remaining ones are skipped with ``"cancelled"``. A
        process-backed block that is already running is terminated so a stuck
        trainer cannot hold the run hostage; a thread-backed block cannot be
        interrupted and is allowed to finish.

        Pass a :class:`~operad_studio.runs.RunRecorder` to observe progress and
        keep the run record; otherwise an ephemeral recorder is used. Pass a
        :class:`~operad_studio.blocks.context.BlockContext` to give real runners
        access to stored files and artifacts.
        """
        recorder = recorder if recorder is not None else RunRecorder()
        recorder.start_run(pipeline.name, (step.id for step in pipeline.steps))
        base_context = context if context is not None else BlockContext(run_id=recorder.run_id)

        steps = pipeline.steps
        by_id = {step.id: step for step in steps}
        successors: dict[str, list[str]] = {step.id: [] for step in steps}
        indegree: dict[str, int] = {step.id: 0 for step in steps}
        for step in steps:
            for binding in step.inputs.values():
                if binding.block in by_id:
                    successors[binding.block].append(step.id)
                    indegree[step.id] += 1

        outputs_by_block: dict[str, dict[str, Any]] = {}
        results: dict[str, BlockResult] = {}
        handoff_dirs: list[Path] = []
        in_flight_processes: dict[str, ProcessBlockCall] = {}
        terminated = False
        cancelled = False
        status = RunStatus.SUCCEEDED

        ready = [step.id for step in steps if indegree[step.id] == 0]
        in_flight: dict[Future[Any], str] = {}
        in_flight_ids: set[str] = set()
        # Blocks downstream of a failure are marked but only skipped when their
        # own turn comes, so a cancellation arriving in between wins, as it did
        # in the sequential executor.
        pending: dict[str, str] = {}

        def release_successors(block_id: str) -> None:
            """Treat a finished block as done for its dependents' readiness."""
            for successor in successors[block_id]:
                indegree[successor] -= 1
                if (
                    indegree[successor] == 0
                    and successor not in results
                    and successor not in in_flight_ids
                ):
                    ready.append(successor)

        def mark_pending(block_id: str, reason: str) -> None:
            """Remember that a block and its dependents cannot run."""
            if block_id in results or block_id in pending or block_id in in_flight_ids:
                return
            pending[block_id] = reason
            for successor in successors[block_id]:
                mark_pending(successor, reason)

        def skip(block_id: str, reason: str) -> None:
            """Skip one block when its turn comes."""
            if block_id in results or block_id in in_flight_ids:
                return
            pending.pop(block_id, None)
            results[block_id] = BlockResult(block=block_id, status=RunStatus.SKIPPED, error=reason)
            recorder.finish_block(block_id, status=RunStatus.SKIPPED, error=reason)
            release_successors(block_id)

        def submit(block_id: str) -> None:
            """Start one block and track its future."""
            nonlocal status
            try:
                step = by_id[block_id]
                inputs = {
                    name: outputs_by_block[binding.block][binding.port]
                    for name, binding in step.inputs.items()
                }
                runner = self._runners.get(step.definition.id)
                wants_log = self._runners.accepts_log(step.definition.id)
                wants_context = self._runners.accepts_context(step.definition.id)
                wants_cancel = self._runners.accepts_cancel(step.definition.id)
                block_context = base_context.for_block(block_id)

                if step.definition.execution == "process":
                    # Handoff copies are transport, not user outputs. Stage them
                    # under the run id so the run can drop them in one step, and
                    # keep them out of the artifact metadata table entirely.
                    artifacts = block_context.artifacts
                    handoff_root = (
                        artifacts.root / STAGING_DIR / block_context.run_id
                        if artifacts is not None
                        else None
                    )
                    if handoff_root is not None:
                        handoff_dirs.append(handoff_root)
                    handoff = ArtifactStore(root=handoff_root) if handoff_root is not None else None
                    spec = replace(block_context.for_process(), handoff_root=handoff_root)
                    packed_inputs = {
                        name: pack(
                            value,
                            artifacts=handoff,
                            block=step.inputs[name].block,
                            run=block_context.run_id,
                        )
                        for name, value in inputs.items()
                    }
                    call = self._launcher().start(
                        block_id,
                        runner,
                        config=step.config,
                        inputs=packed_inputs,
                        spec=spec,
                        wants_log=wants_log,
                        wants_context=wants_context,
                    )
                    in_flight_processes[block_id] = call

                    def invoke() -> Mapping[str, Any]:
                        result = call.result()
                        for message in result["logs"]:
                            recorder.log(message, block=block_id)
                        return result["outputs"]

                else:
                    arguments: dict[str, Any] = {"config": step.config, "inputs": inputs}
                    if wants_log:
                        arguments["log"] = recorder.logger(block=block_id)
                    if wants_context:
                        arguments["context"] = block_context
                    if wants_cancel:
                        arguments["should_cancel"] = should_cancel or (lambda: False)
                    call = cast(Callable[..., Mapping[str, Any]], runner)

                    def invoke() -> Mapping[str, Any]:
                        return call(**arguments)

                recorder.start_block(block_id)
                task = self._threads.submit(invoke)
            except Exception as error:  # setup or submission is a block failure
                message = _describe(error)
                status = RunStatus.FAILED
                results[block_id] = BlockResult(
                    block=block_id, status=RunStatus.FAILED, error=message
                )
                recorder.finish_block(block_id, status=RunStatus.FAILED, error=message)
                for successor in successors[block_id]:
                    mark_pending(successor, f"skipped after failure in {block_id!r}")
                release_successors(block_id)
                return
            in_flight[task] = block_id
            in_flight_ids.add(block_id)

        def cancel_requested() -> bool:
            nonlocal cancelled, status, terminated
            if should_cancel is not None and should_cancel():
                cancelled = True
                if status is RunStatus.SUCCEEDED:
                    status = RunStatus.CANCELLED
                if not terminated:
                    terminated = True
                    # Only this run's workers; other runs keep executing.
                    for call in in_flight_processes.values():
                        call.cancel()
            return cancelled

        def complete(block_id: str, task: Future[Any]) -> None:
            nonlocal status
            in_flight_processes.pop(block_id, None)
            step = by_id[block_id]
            try:
                produced = task.result()
                outputs = _collect_outputs(step, produced)
                recorded = _json_safe(outputs)
            except BlockCancelled:
                if status is RunStatus.SUCCEEDED:
                    status = RunStatus.CANCELLED
                results[block_id] = BlockResult(
                    block=block_id, status=RunStatus.CANCELLED, error="cancelled"
                )
                recorder.finish_block(block_id, status=RunStatus.CANCELLED, error="cancelled")
            except Exception as error:  # a runner failure is data, not control flow
                status = RunStatus.FAILED
                message = _describe(error)
                results[block_id] = BlockResult(
                    block=block_id, status=RunStatus.FAILED, error=message
                )
                recorder.finish_block(block_id, status=RunStatus.FAILED, error=message)
                for successor in successors[block_id]:
                    mark_pending(successor, f"skipped after failure in {block_id!r}")
                release_successors(block_id)
            else:
                recorder.finish_block(block_id, status=RunStatus.SUCCEEDED, outputs=recorded)
                outputs_by_block[block_id] = outputs
                results[block_id] = BlockResult(
                    block=block_id, status=RunStatus.SUCCEEDED, outputs=outputs
                )
                release_successors(block_id)

        try:
            while ready or in_flight:
                if cancel_requested():
                    for step in steps:
                        skip(step.id, "cancelled")
                    pending.clear()
                    ready.clear()
                else:
                    while ready:
                        if cancel_requested():
                            break
                        block_id = ready.pop(0)
                        if block_id in pending:
                            skip(block_id, pending.pop(block_id))
                            continue
                        if block_id in results or block_id in in_flight_ids:
                            continue
                        submit(block_id)
                    if cancelled:
                        for step in steps:
                            skip(step.id, "cancelled")
                        pending.clear()
                        ready.clear()

                if not in_flight:
                    break

                # Poll so cancellation can reach a block that is still running.
                done, _ = wait(in_flight, timeout=0.05, return_when=FIRST_COMPLETED)
                for task in done:
                    block_id = in_flight.pop(task)
                    in_flight_ids.discard(block_id)
                    complete(block_id, task)

            # A cancellation that arrived while the last block was running has
            # no next dispatch boundary, so check once more here.
            if status is RunStatus.SUCCEEDED and should_cancel is not None and should_cancel():
                status = RunStatus.CANCELLED
        finally:
            recorder.finish_run(status)
            for directory in handoff_dirs:
                shutil.rmtree(directory, ignore_errors=True)

        return PipelineRunResult(
            name=pipeline.name,
            status=status,
            results=tuple(results[step.id] for step in steps),
        )


def _collect_outputs(step: WiredBlock, produced: Mapping[str, Any]) -> dict[str, Any]:
    """Check that a runner returned the outputs its definition declares."""
    if not isinstance(produced, Mapping):
        raise TypeError(
            f"runner for {step.definition.id!r} returned "
            f"{type(produced).__name__} instead of a mapping"
        )
    outputs = dict(produced)
    missing = [port.name for port in step.definition.outputs if port.name not in outputs]
    if missing:
        raise ValueError(
            f"runner for {step.definition.id!r} did not produce output(s): {', '.join(missing)}"
        )
    return outputs


def _json_safe(value: Any) -> Any:
    """Return a JSON-serializable view of a produced value.

    Live values (DataFrames, fitted estimators, artifact references) stay in
    ``outputs_by_block`` and in the in-memory result for downstream runners.
    Only the copy written to the run record is reduced: payloads describe
    themselves through ``as_record``, Pydantic models become plain dicts, and
    containers are walked recursively. Unknown objects fall back to their
    string form so a runner can never fail merely because its output was hard
    to record.
    """
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    record = getattr(value, "as_record", None)
    if callable(record):
        try:
            return record()
        except Exception:
            return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _describe(error: Exception) -> str:
    message = str(error)
    return f"{type(error).__name__}: {message}" if message else type(error).__name__
