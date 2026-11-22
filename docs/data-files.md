# Data files

A project can own data files: CSVs, models, or any other bytes a user wants to keep with their work. Revision `0005_data_file_schema` records each file in the `data_files` table, while the contents stay on disk at `<home>/data/files/<project_id>/<id>`. The implementation lives in `operad_studio.api.data_file_store`; see the [database schema](database.md#data-file-schema).

## Adding and reading

File bytes are sent as base64 in JSON:

```bash
curl -X POST http://localhost:8000/api/projects/<project_id>/data-files \
  -H 'Content-Type: application/json' \
  -d '{"name": "input.csv", "content": "YQxiCjEsMg=="}'
```

The response is `201` with `id`, `project_id`, `name`, `size`, `checksum`, and `created_at`. A name must be unique within the project (`409` otherwise). `GET /api/projects/{project_id}/data-files` lists a project's files oldest first. `GET /api/data-files/{id}` returns metadata and `GET /api/data-files/{id}/content` returns the bytes. Unknown ids and projects return `404`.

`DataFileStore.save(project_id, name, data)`, `.list(project_id)`, `.get(id)`, and `.read(id)` offer the same operations in Python. `read()` checks the recorded SHA-256 checksum and raises `DataFileIntegrityError` if the file on disk was changed.

## Out of scope

There is no delete endpoint, upload form, or frontend yet. Data files are not yet connected to pipeline blocks or runs.
