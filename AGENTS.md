# Agent guide

This guide is not exhaustive and can go out of date. Investigate the code and ask questions when something is unclear.

## Vision

Operad Studio is a local, single-user web app: installed on the user's machine, run there, opened in a browser, with all data kept on that machine. It is a visual pipeline studio for data work with scikit-learn and PyTorch blocks. A project holds data files and DAG pipelines built from blocks that load and transform data, fit models, make predictions, evaluate results, and produce visualizations. Fitted models and other outputs become artifacts that later blocks can use. The backend is FastAPI, the frontend Vite/React, SQLite stores metadata, and files live on disk.

It can be considered like an Electron app: a local, single-user desktop tool that happens to run in a browser. The UI should feel like a native utility, not a website — no marketing-style top bars or footers, and as little text as the task needs.

This is context, not a spec. Verify implementation details in the code before relying on this summary.

## Scope

The app has project and pipeline management, a visual pipeline canvas, data-file and artifact handling, pipeline validation, and background runs with logs, events, cancellation, snapshots, and reruns. These foundations are implemented; inspect the existing API and UI before proposing or rebuilding them.

- The block registry includes real tabular loading and preprocessing, supervised and unsupervised scikit-learn models, inference, evaluation, comparison, diagnostics, visualizations, and PyTorch MLP/CNN/Transformer training. Implementations are organized under `apps/api/src/operad_studio/blocks/`, with registrations in `blocks/registry.py`.
- Built-in tabular loaders cover CSV, JSON/NDJSON, and Excel. Image and text preparation blocks exist for PyTorch workflows; data-file storage accepts bytes generally, but that does not mean every file format has a loader. Check the registered blocks before claiming format or modality support.
- The catalog also contains test/mock blocks. Distinguish those from the real data and ML runners when changing or describing product behavior.
- New domain features, API changes, and UI screens should be requested explicitly; do not infer authorization to expand scope from this inventory.
- Docker is a development environment only. Native releases are the production path; there is no production Compose/Docker deployment.
- `../operad-studio-bak` is reference material, never a source to copy code from.

## Development

Native and container workflows are independent: the container mounts the checkout at `/workspace`, keeps `apps/api/.venv` and `apps/web/node_modules` in named volumes, and has its own app data. Docker maps container ports 8000 and 5173 to available loopback ports on the host; `just up` prints the assigned addresses.

`just up` reuses the existing image. `just docker-build` is needed only after Dockerfile or toolchain changes; `docker/entrypoint.sh` resyncs dependencies from the lockfiles on the next start. The `justfile` runs Unix recipes under `bash` and Windows recipes under `cmd.exe`: host recipes stay one command per line, shell scripts are gated with `[unix]`/`[windows]`, and there is no host-side `bash -c`.

Details that are easy to miss:

- The CLI must stay dependency-light because it runs before the app venv exists. It exposes only end-user commands; dev tasks live in the justfile and `scripts/` (`scripts/dev.py`, `scripts/db_wipe.py`). Installers apply migrations through `python -m operad_studio.migrations`, not an `operad` command.
- Filesystem locations go through `operad_studio.paths.get_paths()`, never hard-coded platform paths.
- New SQLAlchemy tables are registered on `operad_studio.api.db.Base` so Alembic autogenerate sees them, and a real migration lands with the models.
- Data file bytes stay under `<home>/data/files`; `data_files` rows hold only metadata. Artifact metadata rows are written only when the artifact store is given a session factory.
- `POST /api/runs` accepts either a stored `pipeline_id` or an inline `definition`; draft runs can also identify a project and saved draft pipeline. Routes live under `/api`, and `/api` never falls through to the SPA.
- Tests use the temporary `OPERAD_STUDIO_HOME` and database from `tests/conftest.py`, never the developer's real data.

Frontend: strict TypeScript, no `any`, explicit prop types. Keep the UI responsive and support light/dark color schemes. Before building any UI, check what shadcn already provides instead of hand-rolling it: `npx shadcn@latest search @shadcn -q <query> -t ui -c apps/web` searches the registry for components, `npx shadcn@latest info -c apps/web` shows the config and installed components, and `npx shadcn@latest add <component> -c apps/web` adds another. Use shadcn components whenever possible.

The installers are dual-mode: a checkout installs from source, a standalone copy installs a release wheel. `install.sh` and `install.ps1` stay behaviorally aligned — same flags, app-home layout, launcher names, and migration step.

Markdown has no column limit; paragraphs stay on one line.

## Workflow

- Issues are short statements of the goal plus dependencies; implementation details belong to the work itself.
- Commits are focused and prefixed with a scope or change type, `scope: description`; refactors and features are not mixed.
- Branches are named `scope/short-name`, for example `feat/added-stuff`, using the same scopes as commits.
- Merge pull requests with a **merge commit** by default so each PR keeps its individual commits. Use a different merge method only when explicitly requested.

## Release

`__version__` in `apps/api/src/operad_studio/__init__.py` stays in sync with release tags. CI and release workflows run only on manual dispatch; publish by dispatching the Release workflow from a `v*` tag.

Release asset names are a contract: `operad_studio-<version>-py3-none-any.whl`, `version.txt`, `SHA256SUMS`, `install.sh`, `install.ps1`. A local smoke test runs `./scripts/build-release.sh`, then `./dist/install.sh --release --wheel dist/*.whl --home /tmp/operad --bin-dir /tmp/operad/bin`.
