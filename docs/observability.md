# Execution observability

Issue #12 makes pipeline execution observable while it runs. The implementation lives in `operad_studio.runs`: typed events are emitted as a run progresses, and a `RunRecorder` folds them into an immutable `RunRecord`. The [run supervisor](runs.md) subscribes `RunStore` to persist these events and serves them through `GET /api/runs/{id}`.

## Recording a run

Pass a recorder to `PipelineExecutor.run()` to keep the events and the final record:

```python
from operad_studio.pipelines import PipelineExecutor
from operad_studio.runs import RunRecorder, RunEvent

events: list[RunEvent] = []
recorder = RunRecorder(observers=[events.append])
run = executor.run(pipeline, recorder=recorder)

assert recorder.record.status == run.status
assert [event.kind for event in events][0] == "run_started"
```

Observers are plain callables called inline, in subscription order, as each event is emitted. A recorder can also be created without observers and subscribed later with `subscribe()`. Without a recorder, the executor uses an ephemeral one and the run still behaves exactly as before.

Each recorder has a run id, generated as a random 128-bit hex value or supplied with `RunRecorder(run_id=...)`. Every event carries that id and a UTC timestamp, so a consumer can identify and order progress without holding the record.

## Events

| Event | `kind` | Emitted when |
| --- | --- | --- |
| `RunStarted` | `run_started` | the run begins, with the pipeline name and block ids |
| `BlockStarted` | `block_started` | a block is about to run |
| `LogEmitted` | `log` | a log line is emitted by the engine or a runner |
| `BlockSucceeded` | `block_succeeded` | a block produced valid outputs |
| `BlockFailed` | `block_failed` | a runner raised or returned invalid outputs |
| `BlockSkipped` | `block_skipped` | a later block could not run after a failure |
| `RunFinished` | `run_finished` | the run ends, with its overall status |

The events form a discriminated union, `RunEvent`, keyed by `kind`. They are immutable and hold plain values, so it is safe to keep the ones an observer receives.

## Run records

`recorder.record` returns the latest `RunRecord`, a frozen snapshot. It has the run `id`, `pipeline`, overall `status`, `started_at`, `finished_at`, a `duration` property, `logs` emitted at run level, and one `BlockRunRecord` per block in execution order. Each block record has its `status`, `started_at`, `finished_at`, `duration`, `outputs`, `error`, and `logs`. `record.block("load")` looks up one block by instance id.

The recorder replaces the snapshot on every event rather than mutating it. A snapshot held by an observer therefore stays as it was when the observer saw it. Block records start as `pending`, move to `running`, and end as `succeeded`, `failed`, or `skipped`; `RunStatus` also carries `cancelled` for a run stopped by its caller. Skipped blocks have no start time.

## Runner logs

Runners keep the two-argument signature used by the [execution engine](execution.md). A runner that wants to emit log lines opts in by declaring a keyword-only `log` callback:

```python
def train(*, config, inputs, log):
    log("loading training data")
    ...
```

`BlockRunnerRegistry` detects that parameter when the runner is registered, and the executor passes a callback bound to the running block only for those runners. The callback accepts one message string. Log lines from a runner land in that block's `logs` and produce `LogEmitted` events; their `block` field identifies the source. Failures are reported separately as `error` on the block record and as `BlockFailed` / `BlockSkipped` events.

Observers run inline while a lock keeps each snapshot update and its notifications atomic. With [parallel blocks](execution.md), events from independent branches interleave, but each observer always sees a record consistent with the event it was given. Slow observers slow execution, so keep them cheap, and let them finish cleanly: an exception from an observer propagates to the caller. The run supervisor persists these events to SQLite while execution proceeds off the request thread.

## Out of scope here

The [database schema](database.md#run-and-artifact-schema) has matching tables, and the [run supervisor](runs.md) subscribes a `RunStore` observer to persist them. The recorder itself still holds only in-memory records. The mock runners do not emit logs; the opt-in callback is exercised by tests and available to blocks that need it.
