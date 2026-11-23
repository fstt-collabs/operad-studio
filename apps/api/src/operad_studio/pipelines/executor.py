"""Synchronous, in-process execution of a wired pipeline."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, cast

from pydantic import BaseModel

from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.registry import BlockRunnerRegistry
from operad_studio.pipelines.models import (
    BlockResult,
    PipelineRunResult,
    RunStatus,
    WiredBlock,
    WiredPipeline,
)
from operad_studio.runs.recorder import RunRecorder


class PipelineExecutor:
    """Run validated pipelines with the runners registered for their blocks.

    The executor resolves each input from the upstream block's outputs, calls
    the block's runner, and collects the outputs for downstream blocks. It is
    deliberately synchronous and keeps all state local to one ``run`` call;
    there are no queues, workers, or scheduling here.
    """

    def __init__(self, runners: BlockRunnerRegistry) -> None:
        self._runners = runners

    def run(
        self,
        pipeline: WiredPipeline,
        *,
        recorder: RunRecorder | None = None,
        should_cancel: Callable[[], bool] | None = None,
        context: BlockContext | None = None,
    ) -> PipelineRunResult:
        """Execute ``pipeline`` and report one result per wired block.

        A runner failure is captured in that block's result instead of
        aborting the whole call. Blocks that depend on a failed or skipped
        block are skipped too, with the reason naming the first bad upstream
        block; independent branches keep running. The run is ``FAILED`` if any
        block failed, or ``CANCELLED`` if cancellation was requested.

        Pass a :class:`~operad_studio.runs.RunRecorder` to observe progress and
        keep the run record; otherwise an ephemeral recorder is used.
        ``should_cancel`` is checked between blocks: when it returns true, the
        run ends as ``CANCELLED`` and the remaining blocks are skipped with a
        ``"cancelled"`` reason. A block that is already running is allowed to
        finish, since runners cannot be interrupted safely in-process.

        Pass a :class:`~operad_studio.blocks.context.BlockContext` to give real
        runners access to stored files and artifacts. Without one, an ephemeral
        context is created from the recorder's run id; that is enough for
        runners that only use config and inputs.
        """
        recorder = recorder if recorder is not None else RunRecorder()
        recorder.start_run(pipeline.name, (step.id for step in pipeline.steps))
        base_context = context if context is not None else BlockContext(run_id=recorder.run_id)

        outputs_by_block: dict[str, dict[str, Any]] = {}
        results: list[BlockResult] = []
        failed: set[str] = set()
        skipped: set[str] = set()
        failure_roots: dict[str, str] = {}
        cancelled = False
        status = RunStatus.SUCCEEDED

        try:
            for step in pipeline.steps:
                if not cancelled and should_cancel is not None and should_cancel():
                    cancelled = True
                    if status is RunStatus.SUCCEEDED:
                        status = RunStatus.CANCELLED

                root: str | None = None
                if cancelled:
                    reason = "cancelled"
                else:
                    blockers = [
                        binding.block
                        for binding in step.inputs.values()
                        if binding.block in failed or binding.block in skipped
                    ]
                    if blockers:
                        root = failure_roots.get(blockers[0], blockers[0])
                        reason = f"skipped after failure in {root!r}"
                    else:
                        reason = ""

                if reason:
                    skipped.add(step.id)
                    if root is not None:
                        failure_roots[step.id] = root
                    recorder.finish_block(step.id, status=RunStatus.SKIPPED, error=reason)
                    results.append(
                        BlockResult(block=step.id, status=RunStatus.SKIPPED, error=reason)
                    )
                    continue

                recorder.start_block(step.id)
                try:
                    inputs = {
                        name: outputs_by_block[binding.block][binding.port]
                        for name, binding in step.inputs.items()
                    }
                    runner = self._runners.get(step.definition.id)
                    arguments: dict[str, Any] = {"config": step.config, "inputs": inputs}
                    if self._runners.accepts_log(step.definition.id):
                        arguments["log"] = recorder.logger(block=step.id)
                    if self._runners.accepts_context(step.definition.id):
                        arguments["context"] = base_context.for_block(step.id)
                    call = cast(Callable[..., Mapping[str, Any]], runner)
                    produced = call(**arguments)
                    outputs = _collect_outputs(step, produced)
                    recorded = _json_safe(outputs)
                except Exception as error:  # a runner failure is data, not a control-flow error
                    failed.add(step.id)
                    failure_roots[step.id] = step.id
                    status = RunStatus.FAILED
                    message = _describe(error)
                    recorder.finish_block(step.id, status=RunStatus.FAILED, error=message)
                    results.append(
                        BlockResult(block=step.id, status=RunStatus.FAILED, error=message)
                    )
                else:
                    recorder.finish_block(step.id, status=RunStatus.SUCCEEDED, outputs=recorded)
                    outputs_by_block[step.id] = outputs
                    results.append(
                        BlockResult(
                            block=step.id,
                            status=RunStatus.SUCCEEDED,
                            outputs=outputs,
                        )
                    )
            # A cancellation that arrived while the last block was running has
            # no next block boundary to be seen at, so check once more here.
            if status is RunStatus.SUCCEEDED and should_cancel is not None and should_cancel():
                status = RunStatus.CANCELLED
        finally:
            recorder.finish_run(status)

        return PipelineRunResult(name=pipeline.name, status=status, results=tuple(results))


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
