"""Parallel execution of a validated pipeline DAG inside one process."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from itertools import chain
from math import isfinite
from traceback import format_exception
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry
from operad_studio.issues import ValidationIssue
from operad_studio.pipelines.models import (
    BlockResult,
    PipelineRunResult,
    RunStatus,
    WiredBlock,
    WiredPipeline,
)
from operad_studio.runs.recorder import RunRecorder


class MissingBlockOutputsError(ValueError):
    """A runner omitted one or more declared outputs."""

    def __init__(self, message: str, ports: list[str]) -> None:
        super().__init__(message)
        self.ports = ports


class PipelineExecutor:
    """Run a wired pipeline, executing independent blocks concurrently.

    The executor resolves each input from the upstream block's outputs and calls
    the block's runner, collecting outputs for downstream blocks. Dependencies
    come from the wired inputs, so every block with no unfinished predecessors
    can run at once in a bounded thread pool.

    The executor never kills or signals a runner: a runner mid-fit cannot be
    interrupted. A whole run is isolated in its own process by
    :class:`~operad_studio.runs.supervisor.RunSupervisor`, which terminates
    that process on cancellation, ending whatever block was executing.
    ``should_cancel`` remains a cooperative stop hint for in-process use,
    checked only at block boundaries.

    State stays local to one ``run`` call; registries and executors hold no
    global state. A runner failure is captured in that block's result and all
    of its transitive dependents are skipped. Independent branches keep going.
    """

    def __init__(self, runners: BlockRunnerRegistry, *, max_block_workers: int = 4) -> None:
        self._runners = runners
        self._max_block_workers = max_block_workers
        self._threads = ThreadPoolExecutor(
            max_workers=max_block_workers, thread_name_prefix="block-worker"
        )

    def close(self) -> None:
        """Stop accepting new block work."""
        self._threads.shutdown(wait=False)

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
        any order. ``should_cancel`` is checked at dispatch boundaries; when it
        returns true, no new blocks start and the remaining ones are skipped
        with ``"cancelled"``. A block already running is allowed to finish.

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
            for binding in chain(step.inputs.values(), *step.repeatable_inputs.values()):
                if binding.block in by_id:
                    successors[binding.block].append(step.id)
                    indegree[step.id] += 1

        outputs_by_block: dict[str, dict[str, Any]] = {}
        results: dict[str, BlockResult] = {}
        cancelled = False
        status = RunStatus.SUCCEEDED

        ready = [step.id for step in steps if indegree[step.id] == 0]
        in_flight: dict[Future[Any], str] = {}
        in_flight_ids: set[str] = set()
        # Blocks downstream of a failure are marked but only skipped when their
        # own turn comes, so a cancellation arriving in between wins.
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

        def fail(block_id: str, error: BaseException) -> None:
            nonlocal status
            if status is RunStatus.SUCCEEDED:
                status = RunStatus.FAILED
            message = _describe(error)
            schema = by_id[block_id].definition.config_schema
            if isinstance(error, MissingBlockOutputsError):
                issue = ValidationIssue(
                    code="missing_block_output",
                    message=str(error),
                    block=block_id,
                    port=error.ports[0] if len(error.ports) == 1 else None,
                    side="output",
                )
            elif isinstance(error, ValidationError) and error.title == schema.get("title"):
                details = error.errors(
                    include_url=False, include_context=False, include_input=False
                )
                # Keep the full validation error in the log, and point to the first
                # reported field in the inspector.
                first = details[0] if details else None
                issue = ValidationIssue(
                    code="invalid_block_config",
                    message=first["msg"] if first else message,
                    block=block_id,
                    field_path=(first["loc"] or None) if first else None,
                )
            else:
                issue = ValidationIssue(
                    code="block_execution_failed", message=message, block=block_id
                )
            recorder.log("".join(format_exception(error)).rstrip(), block=block_id)
            results[block_id] = BlockResult(block=block_id, status=RunStatus.FAILED, error=message)
            recorder.finish_block(block_id, status=RunStatus.FAILED, error=message, issue=issue)
            for successor in successors[block_id]:
                mark_pending(successor, f"skipped after failure in {block_id!r}")
            release_successors(block_id)

        def submit(block_id: str) -> None:
            """Start one block and track its future."""
            try:
                step = by_id[block_id]
                inputs = {
                    name: outputs_by_block[binding.block][binding.port]
                    for name, binding in step.inputs.items()
                }
                inputs.update(
                    {
                        name: [outputs_by_block[binding.block][binding.port] for binding in group]
                        for name, group in step.repeatable_inputs.items()
                    }
                )
                runner = self._runners.get(step.definition.id)
                wants_log = self._runners.accepts_log(step.definition.id)
                wants_context = self._runners.accepts_context(step.definition.id)

                arguments: dict[str, Any] = {"config": step.config, "inputs": inputs}
                if wants_log:
                    arguments["log"] = recorder.logger(block=block_id)
                if wants_context:
                    arguments["context"] = base_context.for_block(
                        block_id, repeatable_inputs=step.repeatable_inputs
                    )
                call = cast(Callable[..., Mapping[str, Any]], runner)

                def invoke() -> Mapping[str, Any]:
                    return call(**arguments)

                recorder.start_block(block_id)
                task = self._threads.submit(invoke)
            except Exception as error:  # setup or submission is a block failure
                fail(block_id, error)
                return
            in_flight[task] = block_id
            in_flight_ids.add(block_id)

        def cancel_requested() -> bool:
            nonlocal cancelled, status
            if not cancelled and should_cancel is not None and should_cancel():
                cancelled = True
                if status is RunStatus.SUCCEEDED:
                    status = RunStatus.CANCELLED
            return cancelled

        def complete(block_id: str, task: Future[Any]) -> None:
            step = by_id[block_id]
            try:
                produced = task.result()
                outputs = _collect_outputs(step, produced)
                recorded = _json_safe(outputs)
            except BaseException as error:  # a runner failure is data, not control flow
                # Futures re-raise whatever the worker raised, including
                # SystemExit/KeyboardInterrupt from a misbehaving runner.
                # Those are block failures too; swallowing them here keeps
                # the finally below from recording a succeeded run.
                fail(block_id, error)
            else:
                recorder.finish_block(block_id, status=RunStatus.SUCCEEDED, outputs=recorded)
                outputs_by_block[block_id] = outputs
                results[block_id] = BlockResult(
                    block=block_id, status=RunStatus.SUCCEEDED, outputs=outputs
                )
                release_successors(block_id)

        completed = False
        try:
            while ready or in_flight:
                if cancel_requested():
                    for step in steps:
                        skip(step.id, "cancelled")
                    pending.clear()
                    ready.clear()
                else:
                    while ready and len(in_flight) < self._max_block_workers:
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

                done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                for task in done:
                    block_id = in_flight.pop(task)
                    in_flight_ids.discard(block_id)
                    complete(block_id, task)

            # A cancellation that arrived while the last block was running has
            # no next dispatch boundary, so check once more here.
            if status is RunStatus.SUCCEEDED and cancel_requested():
                status = RunStatus.CANCELLED
            completed = True
        finally:
            recorder.finish_run(status if completed else RunStatus.FAILED)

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
        raise MissingBlockOutputsError(
            f"runner for {step.definition.id!r} did not produce output(s): {', '.join(missing)}",
            missing,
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
        return _json_safe(value.model_dump(mode="json"))
    record = getattr(value, "as_record", None)
    if callable(record):
        try:
            return _json_safe(record())
        except Exception:
            return str(value)
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    if isinstance(value, float):
        # Starlette refuses to render non-finite floats, so a recorded NaN
        # or infinity would poison every later read of this run.
        return value if isfinite(value) else None
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def _describe(error: BaseException) -> str:
    message = str(error)
    return f"{type(error).__name__}: {message}" if message else type(error).__name__
