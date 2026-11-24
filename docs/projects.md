# Projects

A project is the local container for a body of work. Revision `0003_project_schema` stores one as a row in `app.db` with a random 128-bit id, a unique name, and a creation timestamp. The implementation lives in `operad_studio.api.project_store`; see the [database schema](database.md#project-schema).

## Creating and listing

```bash
curl -X POST http://localhost:8000/api/projects -H 'Content-Type: application/json' -d '{"name": "Demo"}'
curl http://localhost:8000/api/projects
```

`POST /api/projects` returns `201` with `id`, `name`, and `created_at`. Names are trimmed and must be non-empty; an existing name returns `409`. `GET /api/projects` returns projects oldest first. Direct callers can use `ProjectStore.create(name)` and `ProjectStore.list()` instead of HTTP.

A project currently has no files on disk: the `<home>/projects` directory reported by `operad paths` is not created or used for these rows.

## Pipelines

A pipeline definition is stored under a project, not in a JSON file. `POST /api/projects/{project_id}/pipelines` takes a `name` and a `definition` (the same document the [pipeline manager](pipelines.md#format) accepts), `GET /api/projects/{project_id}/pipelines` lists them, and `GET /api/pipelines/{pipeline_id}` returns one with its definition. Names must be unique within a project.

## Data files

A project owns data files whose bytes stay on disk under `<home>/data/files` and whose metadata lives in SQLite. `POST /api/projects/{project_id}/data-files` takes a `name` and base64-encoded `content`; `GET /api/projects/{project_id}/data-files` lists them, and `GET /api/data-files/{id}` and `GET /api/data-files/{id}/content` return metadata and bytes. See [data files](data-files.md).

## Project screen data

`GET /api/projects/{project_id}/context` returns the project together with its pipelines, data files, runs, and artifact metadata in one response, so a screen can load everything it needs in one request. See the [HTTP API](api.md#project-context) for the response shape and ordering.

## Out of scope

There is no frontend for project management yet; projects currently exist only as rows described by the [database schema](database.md).
