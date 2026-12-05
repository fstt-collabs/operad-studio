# Pipeline execution

The execution engine runs a pipeline that has already been validated and wired by the [pipeline manager](pipelines.md). The implementation lives in `operad_studio.pipelines.executor`. HTTP runs are submitted by the [run supervisor](runs.md); this module itself is a plain call that runs one pipeline to completion and returns a result.

## Runners

A `BlockDefinition` is metadata only; the logic lives in a `BlockRunner`, a callable with this shape:

```python
def run(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]: ...
```

It receives the instance config and a mapping from input port name to the values produced upstream, and returns a mapping from output port name to value. A repeatable input port's value is a list of upstream values in link order. `BlockRunnerRegistry` maps block ids to runners, rejects duplicates, and raises `UnknownRunnerError` when an id has no runner. Registries hold no global state, just like `BlockRegistry` and `PipelineManager`.

A runner may opt into a `log` callback and/or a `context` argument by declaring those keyword-only parameters. The registry detects them with `accepts_log(id)` and `accepts_context(id)`, and the executor passes only the services a runner asked for; a `context` or `log` parameter passed positionally is rejected at registration.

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
| `data.load_excel` | Reads one sheet of a stored `.xlsx` workbook into a `Dataset`. |
| `data.cast_columns` | Converts selected columns to common pandas types. |
| `data.date_features` | Adds selected calendar or time features. |
| `data.drop_columns` | Removes selected columns. |
| `data.encode_categorical` | One-hot encodes selected categorical columns. |
| `data.filter_rows` | Keeps rows that match a comparison. |
| `data.group_by` | Aggregates selected columns within groups. |
| `data.handle_missing` | Drops incomplete rows or fills missing values. |
| `data.join` | Joins two datasets on configured keys. |
| `data.k_fold_split` | Emits train and test datasets for a selected fold. |
| `data.load_json` | Reads stored JSON or newline-delimited JSON into a `Dataset`. |
| `data.rename_columns` | Renames selected columns. |
| `data.sample` | Samples rows from a dataset. |
| `data.select_columns` | Keeps selected columns in a configured order. |
| `data.train_test_split` | Emits train and test datasets, optionally stratified by a column. |
| `features.scale` | Standardizes numeric columns into a new `Dataset`. |
| `model.train` | Fits a linear regression, emits a `Model` and a model artifact. |
| `export.file` | Writes an artifact to the outputs directory. |
| `export.dataset` | Writes a dataset as CSV, JSON, or XLSX. |

Wiring `data.load_csv` → `features.scale` → `model.train` → `export.file` runs an end-to-end pipeline. These blocks are small references for block authors, not a modeling library; a real trainer such as KMeans should be its own block. Values crossing between blocks have one representation per kind, described in [values on ports](blocks.md#values-on-ports); the executor passes the live objects along unchanged.

## Execution backends

`PipelineExecutor` handles the whole DAG in one process. It rebuilds the dependency graph from each wired block's `inputs` and `repeatable_inputs`: an input binding names the upstream instance, so a block is ready as soon as all upstream instances have produced their outputs. Ready blocks are dispatched concurrently in a bounded thread pool (`max_block_workers` defaults to 4), so independent branches run in parallel. `PipelineExecutor.close()` shuts the pool down; the app lifespan calls it on shutdown.

The [run supervisor](runs.md) isolates each run in its own spawned process; there is no per-block process backend. `operad_studio.runs.pipeline_process` hands a small picklable `PipelineProcessSpec` — the run id, wired pipeline, project id, and store roots — to the child, which rebuilds its runner registry, `BlockContext`, and recorder and writes progress straight to SQLite. Runners loaded in a spawned child must be importable module-level callables; `RunSupervisor(isolate=False)` keeps an in-process path for custom runners such as locally defined lambdas in tests.

Native thread counts (`OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, `VECLIB_MAXIMUM_THREADS`) are capped at one before numerical libraries load in the worker, so block parallelism does not multiply into hundreds of BLAS threads.

Runners remain ordinary synchronous callables, not coroutines. They never run on the API's request thread or event loop: `POST /api/runs` returns immediately and block logic executes in the spawned worker (or, with `isolate=False`, on the supervisor's thread pool). A long fit therefore does not block the app or other runs, and no runner needs to be `async def`.

## Runner context

A block that needs services outside the pipeline often needs more than its config and inputs. Declaring a keyword-only `context` parameter opts a runner into receiving a `BlockContext`, bound by the executor to the current run and block instance:

```python
def run(*, config, inputs, context: BlockContext, log) -> Mapping[str, Any]: ...
```

`context.read_data_file(file_id)` reads bytes from `DataFileStore`, checking that the file belongs to the run's project. `context.emit_artifact(data, kind=...)` writes through `ArtifactStore.emitter()`, stamping the artifact with the current block and run, and `context.read_artifact(ref)` reads those bytes back with a checksum check. Each helper raises a clear error when the corresponding store was not supplied. `RunSupervisor` derives a fresh context from the store roots on the parent and the spawned child rebuilds it from its spec, so pipelines started through `POST /api/runs` have both stores available; direct `PipelineExecutor` calls can pass their own context or omit it.

`BlockRunnerRegistry.accepts_context(id)` reports the opt-in, just as `accepts_log(id)` does.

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

For each block the executor then:

1. resolves each input, including every entry of a repeatable group, from the upstream block's recorded outputs;
2. calls the runner registered for the step's block id;
3. checks that the returned mapping contains every declared output port; and
4. records the outputs for downstream blocks.

A failed runner is reported on its own block rather than escaping the call. Its transitive dependents are skipped with a reason naming the first bad upstream block; independent branches keep running. The run is `failed` if any block failed. Errors from a runner, including config validation errors, are handled the same way.

## Results

A `PipelineRunResult` has the pipeline `name`, an overall `status`, and one `BlockResult` per step in `WiredPipeline.steps` order, even when blocks finish in a different order:

- `block` — the instance id.
- `status` — `succeeded`, `failed`, or `skipped`.
- `outputs` — the values the runner returned (empty on failure or skip).
- `error` — a failure message or the reason a block was skipped after an earlier one failed.

Live values such as DataFrames and fitted estimators stay in `outputs` for downstream runners. The copy written to the [run record](observability.md) is reduced through each payload's `as_record()` method, so a dataset appears as a row count and column names rather than its full contents.

`RunStatus` is shared by block and pipeline results. The overall status is `succeeded` only when every block succeeded, `cancelled` when a caller stopped the run, and `failed` otherwise.

## Cancellation

`run()` accepts an optional `should_cancel` callback, checked when blocks are dispatched and once more after all blocks finish:

```python
run = executor.run(pipeline, should_cancel=cancel_event.is_set)
```

When it returns true, no further blocks start and every block that has not begun is skipped with the reason `cancelled`; blocks already running are allowed to finish. This is only a dispatch-boundary hint: the runner contract has no cancellation callback, and there is no way to interrupt a block in the middle of a fit. Runs started through `POST /api/runs` are stopped at the pipeline boundary instead — the [run supervisor](runs.md#cancellation) terminates the whole worker process, and whatever block was executing ends with it, including one stuck inside a native call. The parent finalizes the run as `cancelled` and discards the artifacts the aborted run produced.

## Observability

A caller can pass a `RunRecorder` to `run()` to receive progress events and a record of each block while execution is in flight; see [execution observability](observability.md). The recorder serializes snapshot updates and observer notifications with a lock, because parallel blocks emit from several threads. The result above is unchanged for callers that do not need it. Runners may opt into a `log` callback to emit messages for their block.

## Out of scope here

Persisting artifacts produced by blocks is covered by the [artifact store](artifacts.md), and the [database schema](database.md#run-and-artifact-schema) has tables for runs, block runs, and events. The [run supervisor](runs.md) runs pipelines in the background and writes those tables. Loading config files and validating configs against `config_schema` in the manager are not implemented yet.
