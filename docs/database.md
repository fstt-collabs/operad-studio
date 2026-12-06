# Database tooling

The API uses one SQLite database at `<home>/data/app.db`. `operad paths` shows where the app home is; `DATABASE_URL` overrides the database location.

## Applying migrations

Migrations are applied automatically by `just setup`, `just dev`, and `operad start`. To apply them explicitly:

```bash
just setup       # dependencies and migrations
just db-migrate  # migrations only
```

`db-migrate` is a dev task, not an `operad` command; installers apply migrations through the private `python -m operad_studio.migrations` hook. In the container, use `just setup-docker` or `docker compose run --rm dev uv run --project apps/api python scripts/dev.py migrate`.

## Checking migration status

Run `just db-status` before setup or migration to see the configured SQLite file, its installed revision, and what the next migration would do. The command reports fresh, current, legacy, and blocked databases. A blocked migration or unreadable file returns exit code 1.

The command opens an existing database read-only and leaves an absent app home or database absent. It supports file-backed SQLite URLs without URI options and honors `DATABASE_URL` when set.

## Backing up the SQLite database

Run `just db-backup "/path/to/backups"` before upgrading. The command reads the configured SQLite database and saves a consistent copy in a new timestamped directory under the destination. It prints the full path to the snapshot. The snapshot includes committed changes still in SQLite's write-ahead log.

The command copies the database only. For a full app-home backup, stop the app and copy the uploaded files and artifacts as well. Use `operad paths` to locate the app home.

## Upgrading existing databases

Fresh databases start at the `0010_baseline` revision. The migration runner also supports databases at any of the nine original revisions, `0001_initial` through `0009_run_created_at`. It applies any missing legacy migrations in place, marks the result at the baseline, then applies subsequent revisions. The historical scripts are bundled for this path. Rows, uploads, and artifacts stay in the existing app home.

Back up the app home before upgrading and stop running instances first. If the database contains unversioned tables or reports an unknown revision, migration stops. The error shows the SQLite path and the unsupported revision, when present. For an unsupported revision, open the database with the version of Operad Studio that last migrated it or restore a compatible backup. For unversioned tables, restore a backup with its migration history or choose a separate app home to start fresh.

## Resetting a development database

Set `OPERAD_STUDIO_HOME` to the checkout's `.operad-dev` directory and leave `DATABASE_URL` and `OPERAD_STUDIO_DATA_DIR` unset to use the default path inside that home. For example, from the checkout root:

```bash
export OPERAD_STUDIO_HOME="$PWD/.operad-dev"
just db-migrate
```

In PowerShell, use `$env:OPERAD_STUDIO_HOME = Join-Path $PWD.Path '.operad-dev'`.

To reset that database, stop the app and run `just db-wipe`, followed by `just db-migrate`. The wipe requires confirmation unless called as `just db-wipe -- --yes`. It only deletes the configured checkout-local database and SQLite sidecars. Files and artifacts remain in the development home.

Tests use a temporary home and database.

## Project schema

The `projects` table stores a random 128-bit id, a unique name, and a creation timestamp. `operad_studio.api.project_store.ProjectStore` is the writer, exposed as `POST /api/projects` and `GET /api/projects`. Names are trimmed and a duplicate name returns `409`; the list is ordered oldest first. A project is a database row for now — the `<home>/projects` directory from `operad paths` is not created or used yet. See [projects](projects.md).

## Pipeline schema

The `pipelines` table stores a random 128-bit id, a `project_id` foreign key, a name, the definition as JSON, and creation/update timestamps. `operad_studio.api.pipeline_store.PipelineStore` parses the JSON back into a `PipelineDefinition` on read. Names are unique within a project; pipelines cascade when their project is deleted.

`POST /api/projects/{project_id}/pipelines` stores a definition, `GET /api/projects/{project_id}/pipelines` lists a project's pipelines, and `GET /api/pipelines/{pipeline_id}` returns one with its definition. Unknown projects and pipelines return `404`; duplicate names return `409`. See [pipeline definitions](pipelines.md#persistence).

## Data file schema

The `data_files` table stores a random 128-bit id, a `project_id` foreign key, a name, a path relative to `<home>/data/files`, size, checksum, and a creation timestamp. Names are unique within a project, and rows cascade when their project is deleted. `operad_studio.api.data_file_store.DataFileStore` writes the bytes under `<home>/data/files/<project_id>/<id>` and records the metadata in SQLite, so the database is not the file store. See [data files](data-files.md).

## Run and artifact schema

Run and artifact tables live in the same `app.db` and are defined on `operad_studio.api.db.Base` in `operad_studio.api.models`, which Alembic imports through `env.py` so autogenerate sees them.

| Table | Holds |
| --- | --- |
| `pipeline_runs` | One run: its id, optional project id, pipeline name, status, and start/finish times. |
| `block_runs` | One record per block instance, with its position, status, outputs (JSON), and error. Unique per `(run_id, block)`. |
| `run_events` | One progress event: `kind`, `at`, an optional `block`, and the full event as JSON in `payload`. |
| `artifact_metadata` | An artifact's kind, size, checksum, producing block, and optional run id. |

`block_runs` and `run_events` cascade when their run is deleted. Runs cascade when their project is deleted. An artifact outlives its run: its metadata row stays and `run_id` becomes null. Statuses are stored as `RunStatus` strings such as `succeeded`. Artifact metadata may also have no run at all, for artifacts written before any run is persisted. A run's `project_id` is nullable so standalone runs stay valid; runs started through `POST /api/runs` get it from the stored pipeline's project.

The columns mirror the in-memory [run records](observability.md) and [artifact metadata](artifacts.md).

## Writing run records

`operad_studio.api.run_store.RunStore` is the only writer for the run tables. `create_run()` inserts the pending run and its block rows; its `observer(recorder)` is subscribed to a `RunRecorder` and persists each event together with the recorder's latest snapshot in one short transaction. That makes the database a readable view of a run while it is still in flight, not just after it finishes. `get()`, `list()`, and `events()` rebuild typed `RunRecord`s and `RunEvent`s from the rows.

`recover_interrupted()` is called on application startup: runs left `pending` or `running` by a previous process are marked failed with an "interrupted" log event, and their running and pending blocks are finished too. Startup first reaps worker pids recorded by `runs.pids`, so a child orphaned by a hard kill cannot write more events after recovery. `finalize_cancelled()` is the same finalization used by the supervisor when it kills a pipeline process: the run becomes `cancelled`, its running block `cancelled`, and pending blocks `skipped`, each with a log event. Both are idempotent because they only touch unfinished rows.

## Writing artifact metadata

The [artifact store](artifacts.md) writes bytes and JSON files and, when given a session factory, the same metadata as an `artifact_metadata` row. The app creates that database-backed store on startup; a standalone store without a session factory stays file-only. A row links to its run only when the run already exists, so artifacts written before a run is persisted keep a null `run_id`. A failed row write removes the files written by that call.

Artifacts are run-scoped intermediates, not a cache: `discard_run_artifacts()` removes every file and row belonging to a run that was cancelled or whose worker crashed, even artifacts a finished block had written completely. Exports to `outputs/` or a project are user files and are left alone. Surviving runs keep their artifacts, so `GET /api/projects/{project_id}/context` still lists them.

## Out of scope

No UI reads these tables yet. The [run supervisor](runs.md) starts background runs and wires the store into the app lifecycle.
