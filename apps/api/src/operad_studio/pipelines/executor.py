"""Synchronous, in-process execution of a wired pipeline."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from operad_studio.blocks.registry import BlockRunnerRegistry
from operad_studio.pipelines.models import (
    BlockResult,
    PipelineRunResult,
    RunStatus,
    WiredBlock,
    WiredPipeline,
)


class PipelineExecutor:
    """Run validated pipelines with the runners registered for their blocks.

    The executor resolves each input from the upstream block's outputs, calls
    the block's runner, and collects the outputs for downstream blocks. It is
    deliberately synchronous and keeps all state local to one ``run`` call;
    there are no queues, workers, or scheduling here.
    """

    def __init__(self, runners: BlockRunnerRegistry) -> None:
        self._runners = runners

    def run(self, pipeline: WiredPipeline) -> PipelineRunResult:
        """Execute ``pipeline`` and report one result per wired block.

        Execution stops at the first failed block: later blocks are recorded as
        skipped, since their inputs cannot be resolved. A runner failure is
        captured in that block's result instead of aborting the whole call.
        """
        outputs_by_block: dict[str, dict[str, Any]] = {}
        results: list[BlockResult] = []
        failed_at: str | None = None

        for step in pipeline.steps:
            if failed_at is not None:
                results.append(
                    BlockResult(
                        block=step.id,
                        status=RunStatus.SKIPPED,
                        error=f"skipped after failure in {failed_at!r}",
                    )
                )
                continue

            try:
                inputs = {
                    name: outputs_by_block[binding.block][binding.port]
                    for name, binding in step.inputs.items()
                }
                runner = self._runners.get(step.definition.id)
                produced = runner(config=step.config, inputs=inputs)
                outputs = _collect_outputs(step, produced)
            except Exception as error:  # a runner failure is data, not a control-flow error
                failed_at = step.id
                results.append(
                    BlockResult(
                        block=step.id,
                        status=RunStatus.FAILED,
                        error=_describe(error),
                    )
                )
            else:
                outputs_by_block[step.id] = outputs
                results.append(
                    BlockResult(
                        block=step.id,
                        status=RunStatus.SUCCEEDED,
                        outputs=outputs,
                    )
                )

        status = RunStatus.FAILED if failed_at is not None else RunStatus.SUCCEEDED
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


def _describe(error: Exception) -> str:
    message = str(error)
    return f"{type(error).__name__}: {message}" if message else type(error).__name__
