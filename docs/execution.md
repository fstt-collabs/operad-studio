# Pipeline execution

Issue #2 adds the execution engine. It runs a pipeline that has already been validated and wired by the [pipeline manager](pipelines.md). There is no HTTP endpoint, queue, worker, or scheduler here; a run is one synchronous, in-process call. The implementation lives in `operad_studio.pipelines.executor`.

## Runners

A `BlockDefinition` is metadata only; the logic lives in a `BlockRunner`, a callable with this shape:

```python
def run(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]: ...
```

It receives the instance config and a mapping from input port name to the values produced upstream, and returns a mapping from output port name to value. `BlockRunnerRegistry` maps block ids to runners, rejects duplicates, and raises `UnknownRunnerError` when an id has no runner. Registries hold no global state, just like `BlockRegistry` and `PipelineManager`.

`builtin_runner_registry()` supplies runners for the mock blocks:

| Block | Runner |
| --- | --- |
| `source` | Emits `data` from the configured `path`. |
| `transform` | Wraps the incoming `data` with `strategy` and `columns`. |
| `sink` | Consumes `data` and produces no outputs. |

These are deliberately trivial: they make data flow visible in the run result without pulling in file or dataset libraries. The real built-ins use the same runner contract:

| Block | Runner |
| --- | --- |
| `data.load_csv` | Reads a stored CSV into a `Dataset`. |
| `features.scale` | Standardizes numeric columns into a new `Dataset`. |
| `model.train` | Fits a linear regression, emits a `Model` and a model artifact. |
| `export.file` | Writes an artifact to the outputs directory. |

Wiring `data.load_csv` → `features.scale` → `model.train` → `export.file` runs an end-to-end pipeline. These blocks are small references for block authors, not a modeling library; a real trainer such as KMeans should be its own block. Values crossing between blocks have one representation per kind, described in [values on ports](blocks.md#values-on-ports); the executor passes the live objects along unchanged.

## Runner context

A block that needs services outside the pipeline often needs more than its config and inputs. Declaring a keyword-only `context` parameter opts a runner into receiving a `BlockContext`, bound by the executor to the current run and block instance:

```python
def run(*, config, inputs, context: BlockContext, log) -> Mapping[str, Any]: ...
```

`context.read_data_file(file_id)` reads bytes from `DataFileStore`, checking that the file belongs to the run's project. `context.emit_artifact(data, kind=...)` writes through `ArtifactStore.emitter()`, stamping the artifact with the current block and run, and `context.read_artifact(ref)` reads those bytes back with a checksum check. Each helper raises a clear error when the corresponding store was not supplied. `RunSupervisor` derives a fresh context per run from the services installed in `create_app()`, so pipelines started through `POST /api/runs` have both stores available; direct `PipelineExecutor` calls can pass their own context or omit it.

`BlockRunnerRegistry.accepts_context(id)` reports the opt-in, just as `accepts_log(id)` does. A `context` or `log` parameter passed positionally is rejected at registration.

## Running a pipeline

```python
from operad_studio.blocks import builtin_registry, builtin_runner_registry
from operad_studio.pipelines import PipelineExecutor, PipelineManager

pipeline = PipelineManager(builtin_registry()).load("pipeline.json")
run = PipelineExecutor(builtin_runner_registry()).run(pipeline)
```

`run()` walks `WiredPipeline.steps` in order. For each step it:

1. resolves each input from the upstream block's recorded outputs;
2. calls the runner registered for the step's block id;
3. checks that the returned mapping contains every declared output port; and
4. records the outputs for downstream blocks.

A failed runner is reported on its own block rather than escaping the call. Blocks that consume a failed or skipped block's output are skipped with a reason naming the first bad upstream block; independent branches keep running. The run is `failed` if any block failed. Errors from a runner, including config validation errors, are handled the same way.

## Results

A `PipelineRunResult` has the pipeline `name`, an overall `status`, and one `BlockResult` per step in the same order as `steps`:

- `block` — the instance id.
- `status` — `succeeded`, `failed`, or `skipped`.
- `outputs` — the values the runner returned (empty on failure or skip).
- `error` — a failure message or the reason a block was skipped.

Live values such as DataFrames and fitted estimators stay in `outputs` for downstream runners. The copy written to the [run record](observability.md) is reduced through each payload's `as_record()` method, so a dataset appears as a row count and column names rather than its full contents.

`RunStatus` is shared by block and pipeline results. The overall status is `succeeded` only when every block succeeded, `cancelled` when a caller stopped the run, and `failed` otherwise.

## Cancellation

`run()` accepts an optional `should_cancel` callback, checked before each block:

```python
run = executor.run(pipeline, should_cancel=cancel_event.is_set)
```

When it returns true, the run ends as `cancelled` and every remaining block is recorded as `skipped` with the reason `cancelled`; the blocks that already ran keep their results. The callback is checked before each block and once more after the last one, so cancelling while the final block runs still marks the run as cancelled. Cancellation is cooperative at block boundaries — a runner that is already executing is allowed to finish, because Python cannot safely interrupt an arbitrary thread. The [run supervisor](runs.md) passes a `threading.Event.is_set` callback so a run can be cancelled from another thread.

## Observability

A caller can pass a `RunRecorder` to `run()` to receive progress events and a record of each block while execution is in flight; see [execution observability](observability.md). The result above is unchanged for callers that do not need it. Runners may opt into a `log` callback to emit messages for their block.

## Out of scope here

Persisting artifacts produced by blocks is covered by the [artifact store](artifacts.md) (#3), and the [database schema](database.md#run-and-artifact-schema) has tables for runs, block runs, and events. The [run supervisor](runs.md) runs pipelines in the background and writes those tables. Loading config files and validating configs against `config_schema` in the manager are later work.
