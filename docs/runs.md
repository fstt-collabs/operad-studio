# Run supervisor

Issue #13 moves pipeline execution off the request thread. The [execution engine](execution.md) is still a synchronous, in-process call; `operad_studio.runs.supervisor.RunSupervisor` submits each run to a small thread pool and wires its [observability events](observability.md) to the [database](database.md#run-and-artifact-schema). A user can start another run or switch projects while one is executing.

## Starting a run

```
POST /api/runs
{"pipeline_id": "<id of a stored pipeline>"}
```

The route loads the [stored definition](pipelines.md#persistence) from `app.db`, validates it with `PipelineManager` against the block registry kept on `app.state`, starts the run, and returns `202` with `{"run_id": "...", "status": "pending"}`. The run is linked to the project that owns the pipeline, so it appears in that project's [context](api.md#project-context). An unknown pipeline id returns `404`; a stored definition that fails validation returns `422`. The response does not wait for execution. Store a definition with `POST /api/projects/{project_id}/pipelines` first.

## Endpoints

| Route | Result |
| --- | --- |
| `POST /api/runs` | Start a run from a stored pipeline id; `202` with its id and initial status. |
| `GET /api/runs` | Most recently started runs, newest first; `limit` defaults to 100 and is capped at 500. |
| `GET /api/runs/{id}` | Full `RunRecord`: status, times, per-block records, logs, and typed events. `404` when unknown. |
| `POST /api/runs/{id}/cancel` | Request cancellation; `202` with the current summary. `404` when unknown, `409` when the run is not active. |

Routes read from the supervisor stored on `app.state`, so there is no global run registry.

## Concurrency

Each supervisor owns a `ThreadPoolExecutor` sized by `max_run_workers`, which defaults to 4 and can be set with `OPERAD_STUDIO_MAX_RUN_WORKERS`. Runs are independent: several can execute at once, and each has its own recorder, cancellation event, and persisted rows. The SQLite engine already uses WAL mode, foreign keys, and a busy timeout, so worker threads can write while request threads read.

Within a run, the [executor](execution.md#running-a-pipeline) rebuilds the DAG from each block's wired inputs and dispatches every ready block concurrently, up to `max_block_workers`. Blocks declaring `execution="process"` run in spawned worker processes instead, with native BLAS threads capped, so CPU-bound training does not compete with the API event loop for the GIL. `PipelineExecutor.close()` releases those pools during application shutdown.

## Cancellation

`RunSupervisor.cancel(run_id)` sets a `threading.Event` for that run. The executor checks `event.is_set` before each block and once more after the last one, so a run with a single block can still be cancelled. Cancellation is cooperative: a runner that is already executing is allowed to finish, and its block is recorded as `succeeded`. Remaining blocks are `skipped` with the reason `cancelled`, and the run ends as `cancelled`.

Cancelling a queued run works too: when its worker picks it up, every block is skipped. A cancel request for a run that already finished is rejected with `409`; the id is not reused.

## Persistence and crash recovery

`RunStore` writes each event in its own short transaction together with the latest run and block snapshots, so `GET /api/runs/{id}` shows progress while a run is in flight. On application startup, the lifespan calls `store.recover_interrupted()`: runs left `pending` or `running` by an earlier process are marked `failed` with an "interrupted" log event, their running blocks are failed, and their pending blocks are skipped. On shutdown, active runs are asked to cancel.

The worker pool is in-memory only. There is no queue, scheduling, worker identity, or heartbeat: after a crash the unfinished runs are reconciled from the database, not resumed.

## Out of scope

No frontend surfaces runs yet. Artifacts appear in a block's recorded outputs through their reference, and their metadata rows are linked to the run by the [artifact store](artifacts.md#emitting-an-artifact). Authentication, per-project isolation, durable result values across restarts, and resuming interrupted runs are future work.
