# How to add a block

A block is two things: a `BlockDefinition` (what it is) and a runner (what it does). This note walks through adding one to the built-in set. The [block contracts](blocks.md), [pipeline manager](pipelines.md), and [execution engine](execution.md) explain the surrounding pieces.

## 1. Define the config and the port types

Put config in a Pydantic model so validation and the catalog's JSON Schema come from one place. Port `data_type` values come from `operad_studio.blocks.types`; datasets carry a `Dataset` wrapping a pandas DataFrame, models carry a `Model`, and artifacts carry an `ArtifactRef` (all defined in `operad_studio.blocks.values`; see [values on ports](blocks.md#values-on-ports)).

```python
from pydantic import BaseModel, Field

from operad_studio.blocks import BlockDefinition, DATASET, Port


class ThresholdConfig(BaseModel):
    column: str = Field(min_length=1)
    limit: float = 0.0


THRESHOLD = BlockDefinition.from_config_model(
    id="features.threshold",
    name="Threshold",
    version="0.1.0",
    description="Mark rows above a limit.",
    config_model=ThresholdConfig,
    inputs=(Port(name="data", data_type=DATASET),),
    outputs=(Port(name="data", data_type=DATASET),),
)
```

Ids are lowercase dotted identifiers, unique in the registry. Port names are lowercase identifiers, unique per side. Set `required=False` on an input only when the runner can do its job without a link to that port. Set `repeatable=True` on an input when it should accept any number of links; the runner then receives a list in link order, and no output can be repeatable.

## 2. Write a runner

A runner is a callable with keyword-only `config` and `inputs`; it returns a mapping from output port name to value. Declare `log` and/or `context` only if you need them — the executor inspects the signature and passes just the services you asked for. A whole pipeline runs in its own process, so cancelling a run terminates that process; runners do not need a cancellation callback of their own. A runner already executing is never asked to stop — a fit cannot be wound down cleanly from the outside — so cancellation ends the block along with the pipeline process.

```python
from collections.abc import Mapping
from typing import Any

import pandas as pd

from operad_studio.blocks import Dataset, as_dataset


def run_threshold(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    settings = ThresholdConfig.model_validate(config)
    source = as_dataset(inputs["data"])
    frame = source.frame.copy()
    frame["above"] = frame[settings.column] > settings.limit
    return {"data": Dataset(frame)}
```

Copy an incoming frame before changing it. Raise a normal exception for bad config or data; the executor records it on that block and skips its dependents rather than aborting the run. To read a stored file or write an artifact, add `context: BlockContext` and call `context.read_data_file(file_id)`, `context.emit_artifact(data, kind=...)`, or `context.read_artifact(ref)`. Add `log: Callable[[str], None]` to emit messages shown on the block in run records.

If a value is large, give it an `as_record()` method that returns a short JSON-safe summary. That is what gets written to run logs; the live value still reaches downstream blocks unchanged.

## 3. Register the definition and the runner

Add both to a built-in module (`operad_studio.blocks.builtins` for mocks, `operad_studio.blocks.real` for real blocks), export the collections, and include them in `builtin_registry()` and `builtin_runner_registry()` in `blocks/registry.py`. Those two registries are what the HTTP catalog and the run supervisor use, so registration makes the block visible in `GET /api/blocks` and runnable in a stored pipeline.

A plugin can instead build its own `BlockRegistry` and `BlockRunnerRegistry` and pass them to `PipelineManager` and `PipelineExecutor`; nothing in the contracts depends on global state.

## 4. Test it

Add a test module under `apps/api/tests` that covers the definition's ports and config schema, a direct runner call with realistic values, and a failure or two (bad config, wrong value type). For a real block, also wire a small pipeline and run it through the executor or the `client` fixture with `POST /api/runs`, checking any stored artifact and recorded outputs. `tests/conftest.py` supplies a throwaway app home and database; never point a test at a real one.

## 5. Update the docs and keep the catalog in sync

Add the block id and a one-line description to the table in [blocks](blocks.md#registry) and, if it changes how a service is used, the relevant note ([data files](data-files.md), [artifacts](artifacts.md), or [execution](execution.md)). Configuration options come from the Pydantic model's field descriptions, so the catalog returned by `GET /api/blocks` stays in sync automatically. CPU-bound blocks need no special marker: each pipeline run already gets its own process, and execution stays off the request thread, so a long fit does not block the app. Cancellation is at the pipeline level: it stops that process and whatever block is running in it, rather than signalling the block. Runners stay ordinary synchronous callables; they do not need to be `async def`. Runners loaded in that process must be importable module-level callables; the in-process `RunSupervisor(isolate=False)` path is for tests with locally defined runners.
