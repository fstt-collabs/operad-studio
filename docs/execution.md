# Pipeline execution

The execution engine runs a pipeline that has already been validated and wired by the [pipeline manager](pipelines.md). The implementation lives in `operad_studio.pipelines.executor`. HTTP runs are submitted by the [run supervisor](runs.md); this module itself is a plain, synchronous call.

## Runners

A `BlockDefinition` is metadata only; the logic lives in a `BlockRunner`, a callable with this shape:

```python
def run(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]: ...
```

It receives the instance config and a mapping from input port name to the values produced upstream, and returns a mapping from output port name to value. `BlockRunnerRegistry` maps block ids to runners, rejects duplicates, and raises `UnknownRunnerError` when an id has no runner. Registries hold no global state, just like `BlockRegistry` and `PipelineManager`.

A runner may opt into a `log` callback and/or a `context` argument by declaring those keyword-only parameters. The registry detects them with `accepts_log(id)` and `accepts_context(id)`.

## Execution backends

`BlockDefinition.execution` selects where a runner runs:

| Mode | Backend | Use for |
| --- | --- | --- |
| `thread` (default) | bounded thread pool inside the executor | I/O-bound loaders, exporters, and lightweight transforms |
| `process` | `spawn`ed worker process | CPU-bound trainers such as `model.train` |

A process gives heavy work a real CPU and an isolated crash domain instead of competing with the API's event loop for the GIL. Native thread counts (`OMP_NUM_THREADS`, `MKL_NUM_THREADS`, etc.) are capped to one per worker so DAG parallelism does not multiply into hundreds of BLAS threads. `PipelineExecutor.close()` releases both pools; the app lifespan calls it on shutdown.

The block context crosses the process boundary as a small `BlockProcessSpec` holding only run identity and store roots; the worker rebuilds its own stores. Runners' log callbacks cannot cross processes, so the worker collects log lines and the parent replays them through the recorder with the right block attribution.

## Runner context

A block that needs services outside the pipeline declares a keyword-only `context` parameter and receives a `BlockContext` bound to the current run and block instance:

```python
def run(*, config, inputs, context: BlockContext, log) -> Mapping[str, Any]: ...
```

`context.read_data_file(file_id)` reads bytes from `DataFileStore`, checking that the file belongs to the run's project. `context.emit_artifact(data, kind=...)` writes through `ArtifactStore.emitter()`, stamping the artifact with the current block and run, and `context.read_artifact(ref)` reads those bytes back with a checksum check. Each helper raises a clear error when the corresponding store was not supplied. `RunSupervisor` derives a fresh context per run from the services installed in `create_app()`; direct `PipelineExecutor` calls can pass their own context or omit it.

## Running a pipeline

```python
from operad_studio.blocks import builtin_registry, builtin_runner_registry
from operad_studio.pipelines import PipelineExecutor, PipelineManager

pipeline = PipelineManager(builtin_registry()).load("pipeline.json")
executor = PipelineExecutor(builtin_runner_registry())
try:
    run = executor.run(pipeline)
finally:
    executor.close()
```

`run()` rebuilds the dependency graph from each wired block's `inputs`: an input binding names the upstream instance, so a block is ready as soon as every upstream instance has produced its outputs. Ready blocks are dispatched concurrently, up to `max_block_workers`; process blocks use a separate pool of at most `max_process_workers`.

For each block the executor then:

1. resolves each input from the upstream block's recorded outputs;
2. calls the runner registered for the step's block id;
3. checks that the returned mapping contains every declared output port; and
4. records the outputs for downstream blocks.

A failed runner is reported on its own block rather than escaping the call. The block's transitive dependents are skipped with a reason naming the first bad upstream block; independent branches keep running. The run is `failed` if any block failed. Errors from a runner, including config validation errors, are handled the same way.

## Results

A `PipelineRunResult` has the pipeline `name`, an overall `status`, and one `BlockResult` per step **in `WiredPipeline.steps` order**, even when blocks finish in a different order:

- `block` — the instance id.
- `status` — `succeeded`, `failed`, or `skipped`.
- `outputs` — the values the runner returned (empty on failure or skip).
- `error` — a failure message or the reason a block was skipped after an earlier one failed.

Live values such as DataFrames and fitted estimators stay in `outputs` for downstream runners. The copy written to the [run record](observability.md) is reduced through each payload's `as_record()` method, so a dataset appears as a row count and column names rather than its full contents.

`RunStatus` is shared by block and pipeline results. The overall status is `succeeded` only when every block succeeded, `cancelled` when a caller stopped the run, and `failed` otherwise.

## Cancellation

`run()` accepts an optional `should_cancel` callback, checked before each block is dispatched and once more after all blocks finish:

```python
run = executor.run(pipeline, should_cancel=cancel_event.is_set)
```

When it returns true, no further blocks start and every block that has not begun is skipped with the reason `cancelled`; blocks already running are allowed to finish. Cancellation is cooperative: a runner already executing cannot be interrupted safely, and a process block is not killed mid-task because that could leave its artifacts in an unknown state. The [run supervisor](runs.md) passes a `threading.Event.is_set` callback so a run can be cancelled from another thread.

## Observability

A caller can pass a `RunRecorder` to `run()` to receive progress events and a record of each block while execution is in flight; see [execution observability](observability.md). The recorder serializes snapshot updates and observer notifications with a lock, because parallel blocks emit from several threads. The result above is unchanged for callers that do not need it. Runners may opt into a `log` callback to emit messages for their block.

## Out of scope here

Persisting artifacts produced by blocks is covered by the [artifact store](artifacts.md) (#3), and the [database schema](database.md#run-and-artifact-schema) has tables for runs, block runs, and events. The [run supervisor](runs.md) runs pipelines in the background and writes those tables. Loading config files and validating configs against `config_schema` in the manager are later work.
