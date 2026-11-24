"""Subprocess execution for blocks declared as heavy.

A worker process gives CPU-bound runners a real CPU (and an isolated crash
domain) instead of competing with the API's event loop for the GIL. Runners are
module-level callables, so they can be pickled to a spawned worker; the block
context travels as a small :class:`BlockProcessSpec` and is rebuilt there.

Logs cannot cross the process boundary as callbacks, so the worker collects
them and returns them with the outputs. The executor replays them through the
recorder in the parent process, preserving per-block attribution.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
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
