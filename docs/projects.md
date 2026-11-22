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

## Out of scope

Data files are not linked to projects yet, and there is no frontend for project management. Those are later work in the [database schema](database.md) series.
