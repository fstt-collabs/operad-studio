# Agent guide

## Context

Operad Studio is a local, single-user web app: installed on the user's machine, run there, opened in a browser, with all data kept on that machine. The product idea is a visual wrapper around scikit-learn. A project holds data files and any number of linear pipelines built from blocks that load and transform data, fit models, make predictions, and produce charts. Blocks have inputs, outputs, and parameters. Fitted models and other outputs are stored as artifacts that later blocks can use. The backend is FastAPI, the frontend Vite/React, SQLite stores metadata, and files live on disk.

That is the intended product, not the current state. The repo is a scaffold: the platform foundation exists, but projects, files, execution, and artifacts are not implemented. The first Alembic revision is empty on purpose. Build foundations when asked, but domain CRUD, a pipeline canvas, and an execution engine are separate tasks that need to be requested explicitly. Docker is a development environment only, native releases are the production path, and there is no production Compose/Docker deployment. `../operad-studio-bak` is reference material; never copy code from it.

## Development

The native and container workflows are independent. The container mounts the checkout at `/workspace`, keeps `apps/api/.venv` and `apps/web/node_modules` in named volumes, and has its own app data. Both workflows bind ports 8000/5173, so only one dev server should run at a time. `just up` reuses the existing image; `just docker-build` is needed only after changing `docker/Dockerfile` or a toolchain version, because `docker/entrypoint.sh` resyncs dependencies from the lockfiles on the next start. The `justfile` is cross-platform: Unix recipes run under `bash`, Windows recipes under `cmd.exe`. Keep host recipes to one command per line, gate shell scripts with `[unix]`/`[windows]`, and avoid host-side `bash -c`.

A few technical details are easy to miss while working. The CLI must stay dependency-light because it runs before the app venv exists. Resolve filesystem locations through `operad_studio.paths.get_paths()` rather than hard-coding platform paths. Register new SQLAlchemy tables on `operad_studio.api.db.Base` so Alembic autogenerate sees them, and add a real migration when models land. Routes live under `/api`, and `/api` must never fall through to the SPA. Tests use the temporary `OPERAD_STUDIO_HOME` and database from `tests/conftest.py`, so they never touch a developer's real data.

On the frontend, use strict TypeScript with no `any` and explicit prop types. The shell should stay responsive and support light/dark color schemes. The two installers are dual-mode: a checkout installs from source, a standalone copy installs a release wheel. Keep `install.sh` and `install.ps1` behaviorally aligned — same flags, app-home layout, launcher names, and migration step. Markdown has no column limit; keep paragraphs on one line.

## Workflow

Issues are short statements of the goal plus any dependencies; leave implementation details to the work itself. Commits are focused and prefixed with a scope or change type, `scope: description`, without mixing refactors and features. Merge pull requests with a **merge commit** only — never squash or rebase — so every PR becomes one divider in the history with its individual commits preserved beneath it.

## Release

Keep `__version__` in `apps/api/src/operad_studio/__init__.py` in sync with release tags. CI and release workflows run only on manual dispatch; publish by dispatching the Release workflow from a `v*` tag. Release asset names are a contract: `operad_studio-<version>-py3-none-any.whl`, `version.txt`, `SHA256SUMS`, `install.sh`, and `install.ps1`. To smoke-test a release locally, run `./scripts/build-release.sh`, then install the wheel with `./dist/install.sh --release --wheel dist/*.whl --home /tmp/operad --bin-dir /tmp/operad/bin`.
