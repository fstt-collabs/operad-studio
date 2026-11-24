"""Pass block values across a process boundary by artifact id.

Large payloads such as DataFrames are written to the artifact store in the
parent and only a small reference is sent to the worker process. The worker
reads the bytes back and rebuilds the live value before calling the runner, so
runners keep the same port contracts whether they run in a thread or a process.

These are internal transport copies, not block outputs: the executor writes
them through a file-only store, so they never appear in the artifact metadata
table or in a project's artifact list.
"""

from __future__ import annotations

import pickle
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks.values import Dataset, Metrics, Model

_LIVE_TYPES = (Dataset, Model, Metrics)


@dataclass(frozen=True, slots=True)
class ArtifactValue:
    """A live value stored as an artifact, identified by its reference."""

    ref: ArtifactRef
    kind: str


def pack(
    value: Any,
    *,
    artifacts: ArtifactStore | None,
    block: str,
    run: str,
) -> Any:
    """Replace live payloads with artifact references for a worker process."""
    if isinstance(value, ArtifactValue):
        return value
    if isinstance(value, _LIVE_TYPES):
        if artifacts is None:
            return value
        kind = value.__class__.__name__.lower()
        ref = artifacts.write(pickle.dumps(value), kind=f"handoff.{kind}", block=block, run=run)
        return ArtifactValue(ref=ref, kind=value.__class__.__name__)
    if isinstance(value, Mapping):
        return {
            key: pack(item, artifacts=artifacts, block=block, run=run)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        packed = [pack(item, artifacts=artifacts, block=block, run=run) for item in value]
        return tuple(packed) if isinstance(value, tuple) else packed
    return value


def unpack(value: Any, *, artifacts: ArtifactStore | None) -> Any:
    """Rebuild live payloads from artifact references in a worker process."""
    if isinstance(value, ArtifactValue):
        if artifacts is None:
            raise RuntimeError("no artifact store is available to unpack a handoff value")
        return pickle.loads(artifacts.read(value.ref))
    if isinstance(value, Mapping):
        return {key: unpack(item, artifacts=artifacts) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        restored = [unpack(item, artifacts=artifacts) for item in value]
        return tuple(restored) if isinstance(value, tuple) else restored
    return value
