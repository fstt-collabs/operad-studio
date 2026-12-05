# HTTP API

The FastAPI app serves every route under `/api`; the SPA is mounted elsewhere so an unknown `/api/...` path returns `404` instead of `index.html`. Interactive documentation and the full route list are at `/api/docs`. This note covers the discovery routes a project and pipeline screen needs first; the routes that create and read individual records are described in [projects](projects.md), [pipelines](pipelines.md), [data files](data-files.md), and [runs](runs.md).

## Block catalog

The block registry is created once at startup and shared by the catalog and run validation. A block added to `app.state.block_registry` is therefore immediately visible in the catalog and accepted by pipeline validation; execution still needs a matching runner registered with the executor.

| Route | Result |
| --- | --- |
| `GET /api/blocks` | All registered `BlockDefinition`s, sorted by id. |
| `GET /api/blocks/{id}` | One definition; `404` when the id is not registered. |

Each entry carries `id`, `name`, `version`, `description`, ordered `inputs` and `outputs` (each with `name`, `data_type`, `required`, and an optional `repeatable`), and `config_schema`. That is enough to render a block palette, check port compatibility, and build configuration forms without a second source of truth. See [block definitions](blocks.md#http-catalog) for the contracts behind those fields.

## Draft validation

```
POST /api/pipelines/validate
```

Accepts `{ "name": ..., "blocks": [...], "links": [...] }` and returns a [`ValidationReport`](pipelines.md#validating-a-draft) with every issue found and its `code`, `message`, `severity`, and optional `block`/`port`/`side`. It uses the same registry and rules as run-time validation, accepts incomplete drafts, and has no side effects. A UI can call it debounced while editing a graph; `POST /api/projects/{project_id}/pipelines` still stores definitions without validating them, and a run still validates strictly before starting.

## Project context

```
GET /api/projects/{project_id}/context
```

Returns the project's `ProjectInfo` plus four groups in one response:

```json
{
  "project": {"id": "…", "name": "Demo", "created_at": "…"},
  "pipelines": [{"id": "…", "project_id": "…", "name": "…", "created_at": "…", "updated_at": "…"}],
  "data_files": [{"id": "…", "project_id": "…", "name": "…", "size": 0, "checksum": "…", "created_at": "…"}],
  "runs": [{"id": "…", "pipeline": "demo", "status": "succeeded", "started_at": "…", "finished_at": "…"}],
  "artifacts": [{"id": "…", "kind": "model", "size": 0, "checksum": "…", "block": "train", "run_id": "…"}]
}
```

`404` means the project does not exist; a new project returns empty lists. Pipelines and data files are oldest first, runs newest first, and artifacts follow the order of the runs that produced them. The entries are summaries: fetch `GET /api/pipelines/{id}` for a definition, `GET /api/data-files/{id}/content` for bytes, or `GET /api/runs/{id}` for logs and events. Artifacts are the metadata rows written by the [artifact store](artifacts.md); their bytes are not served by this endpoint yet.

A run belongs to the project that owned the pipeline it started from, so runs started by `POST /api/runs` and their artifacts appear here. Standalone runs with no project stay out of every context. All four groups are read in one database session, so the screen sees a single snapshot.
