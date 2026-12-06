# Run supervisor

`operad_studio.runs.supervisor.RunSupervisor` starts pipeline runs off the request thread. The [execution engine](execution.md) runs one wired pipeline to completion in-process; the supervisor executes each run in its own spawned process, wires its [observability events](observability.md) into the [database](database.md#run-and-artifact-schema), and owns cancellation. A user can start another run or switch projects while one is executing.

## Starting a run

```
POST /api/runs
{"pipeline_id": "<id of a stored pipeline>"}
```

The route loads the [stored definition](pipelines.md#persistence) from `app.db` or accepts an unsaved `definition` in place of `pipeline_id`. A draft can include `project_id` to use that project's files and `draft_pipeline_id` to link it to its saved source. The route validates the chosen definition and returns `202` with `{"run_id": "...", "status": "pending"}` without waiting for execution. An unknown pipeline id returns `404` and a definition that fails validation returns `422`.

## Run snapshots

Before starting the worker, the API saves the exact definition it validated and the registered block version for each block instance. The worker records the IDs and checksums of external data files and artifacts it uses, including files whose IDs are read from another dataset. The snapshot stays with the run if the saved source pipeline is edited or deleted. Runs created before snapshots were introduced have no saved definition.

In the Runs tab, open a run's context menu and choose **Open snapshot as draft** to load its definition into a new unsaved draft. **Rerun snapshot** starts a separate run using the recorded definition. Both actions are also available above the selected run's logs. Use **Unlinked runs** to find standalone drafts and runs whose source pipeline was deleted. Replay checks that the block versions and input bytes still match and reports missing and changed dependencies. Snapshots retain input identities while file and artifact bytes stay in their existing stores. Restoring a definition does not restore deleted data or freeze random seeds that were unset in that definition.

## Endpoints

| Route | Result |
| --- | --- |
| `POST /api/runs` | Start a run from a stored pipeline id or an inline draft. Returns `202` with its id and initial status. |
| `GET /api/runs` | Most recently started runs, newest first; `limit` defaults to 100 and is capped at 500. |
| `GET /api/runs/{id}` | Full `RunRecord`: status, times, per-block records, logs, and typed events. `404` when unknown. |
| `GET /api/runs/{id}/snapshot` | Recorded definition, block versions by instance id, and external input identities. `404` when unavailable. |
| `POST /api/runs/{id}/rerun` | Start a new run from the snapshot. Returns `409` while the original run is active or if dependencies are missing or changed. |
| `POST /api/runs/{id}/cancel` | Request cancellation; `202` with the current summary. `404` when unknown, `409` when the run is not active. |

Routes read from the supervisor stored on `app.state`, so there is no global run registry.

## Concurrency

Each supervisor owns a `ThreadPoolExecutor` sized by `max_workers`, which defaults to 4. `OPERAD_STUDIO_MAX_RUN_WORKERS` sets the fallback until a limit is saved in Settings. The dialog stores execution limits, theme, and canvas preferences in `<config>/settings.json`. Execution changes take effect after restarting the app; theme and canvas changes apply immediately. The supervisor's threads only wait on workers and finalize rows; the heavy work and the executor's block threads live in the child process. Runs are independent: several can execute at once, and each has its own run id, recorder, PID file, and persisted rows. Within a run, the child dispatches ready blocks concurrently in a bounded thread pool (four workers by default), adjustable in Settings. The SQLite engine already uses WAL mode, foreign keys, and a busy timeout, so workers can write while request threads read. `POST /api/runs` returns as soon as the worker is spawned, and block logic never runs on the request thread or the event loop, so a long fit does not make the app unresponsive or hold up other runs.

## Worker process

`operad_studio.runs.pipeline_process.start_pipeline(spec)` spawns a daemon process with the `spawn` start method. `PipelineProcessSpec` carries only picklable data — the run id, wired pipeline, project id, and store roots — and the child rebuilds its runner registry, `BlockContext`, and recorder from it, writing progress straight to SQLite. Runners loaded in that process must therefore be importable module-level callables; `RunSupervisor(isolate=False)` keeps the in-process path for custom runners that cannot be spawned, such as locally defined lambdas in tests.

`limit_native_threads()` caps `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, and `VECLIB_MAXIMUM_THREADS` at one before numerical libraries load, in both the parent and the child, so block parallelism does not multiply into large native thread pools.

## Cancellation

Cancellation stops a pipeline, not an individual block. A runner already executing gets no signal and cannot be interrupted mid-call: a `model.train` block in the middle of a fit will not stop cleanly, and a Python thread cannot be killed safely. The only cancellation boundary is the process that owns the run: `RunSupervisor.cancel(run_id)` terminates it, escalating to a kill if it will not stop, then removes its PID file and finalizes the run in the parent before returning. Whatever block was executing ends with the process, including one stuck inside a native call; there is no per-block kill. Blocks that already finished keep the events they wrote; their artifacts are discarded with the rest of the run. `RunStore.finalize_cancelled()` marks the run `cancelled`, gives running blocks that status, and skips pending blocks with the same cancellation reason. A cancel request for a run that is unknown, already finished, or already being cancelled by another caller returns false, which the route turns into `404` or `409`. A watcher finalizing a killed run first does not change that first caller's successful response. A run stopped before any block finishes still has its pending blocks skipped by the finalizer, and its id is never reused.

The child cannot clean up after being killed, so the supervisor removes that run's artifacts with `operad_studio.artifacts.cleanup.discard_run_artifacts()`: its metadata rows and the matching object and metadata files are deleted. Artifacts are run-scoped intermediates and an aborted run is never resumed, so even a fully written artifact is discarded. Exported copies under `<home>/outputs` or in a project are user files and are deliberately left alone; object files without metadata have no run id and are swept at the next startup. Only the aborted run's ids are touched, so other runs can keep writing.

On shutdown the supervisor cancels and finalizes all active runs, discarding the artifacts of those it finalizes. With `isolate=False`, cancellation falls back to a `threading.Event` that the executor checks only at block boundaries: a runner already executing has no way to stop and is allowed to finish, and remaining blocks are skipped with the reason `cancelled`.

## Persistence and crash recovery

`RunStore` writes each event in its own short transaction together with the latest run and block snapshots, so `GET /api/runs/{id}` shows progress while a run is in flight. On application startup the lifespan stops orphaned workers first: `operad_studio.runs.pids.reap_orphans()` reads the small PID files written under `<home>/data/run-pids`, checks the recorded process start tick on Linux to avoid recycled ids, sends `SIGTERM` to stale workers, and removes the files. It then sweeps artifact leftovers with `clean_orphans()` and `clean_artifact_rows()` and calls `store.recover_interrupted()`: runs left `pending` or `running` by an earlier process are marked `failed` with an "interrupted" log event, their running blocks are failed, and their pending blocks are skipped.

The worker pool is in-memory only. There is no queue, scheduling, worker identity, or heartbeat: after a crash the unfinished runs are reconciled from the database, not resumed.

## Out of scope

Artifacts appear in a block's recorded outputs through their reference, and their metadata rows are linked to the run by the [artifact store](artifacts.md#emitting-an-artifact). Authentication, per-project isolation, durable result values across restarts, and resuming interrupted runs are not supported.
