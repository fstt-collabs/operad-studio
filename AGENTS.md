# Agent guide

Operad Studio is a local-first, single-user data pipeline studio. The repo is a scaffold: the platform foundation exists, but projects, files, execution, and artifacts do not.

## Scope

- Keep it local and single-user: no accounts, auth, cloud sync, or telemetry.
- No domain CRUD, canvas, or execution engine unless the task asks for it. The initial Alembic revision is empty on purpose.
- Docker is development only; native releases are production. Do not add a production Compose deployment.
- `../operad-studio-bak` is reference only; do not copy code from it.

## Layout

`apps/api/src/operad_studio/`: `api/` (FastAPI app, settings, SQLAlchemy), `blocks/`, `cli/`, `migrations/`, `paths.py`, `pipelines/`. Tests in `apps/api/tests/`, SPA in `apps/web/`, installers in `scripts/`, dev image in `docker/`.

## Commands

Prefer `just`: `setup`, `dev`, `check`, `test`, `release`, `setup-docker`, `dev-docker`. Direct equivalents: `uv sync --project apps/api --frozen`, `uv run --project apps/api pytest`, `uv run --project apps/api ruff check .`, `uv run --project apps/api ruff format --check .`, `uv run --project apps/api pyright`, `npm --prefix apps/web ci --include=dev`, `npm --prefix apps/web run lint`, `npm --prefix apps/web run typecheck`.

Native and container workflows are independent: separate environments, app data, and ports 8000/5173. Run one dev server at a time. The `justfile` uses `bash` on Unix and `cmd.exe` on Windows; keep host recipes to one command per line and gate shell scripts with `[unix]`/`[windows]`. `just up` reuses the image; rebuild only after Dockerfile or toolchain changes.

## Conventions

- Python 3.13+, `from __future__ import annotations`, Ruff (line length 100, double quotes), dependency-light CLI, filesystem paths via `get_paths()`.
- Register SQLAlchemy tables on `operad_studio.api.db.Base`; add a real migration when models land.
- Routes live under `/api`; `/api` must never fall through to the SPA.
- Tests use the temporary `OPERAD_STUDIO_HOME` and database from `tests/conftest.py`.
- Strict TypeScript, no `any`, explicit props; API calls in `src/api/client.ts`, shared types in `src/api/types.ts`, no hard-coded API host; responsive shell with light/dark.
- `install.sh` and `install.ps1` are dual-mode and behaviorally aligned. Release asset names are a contract: `operad_studio-<version>-py3-none-any.whl`, `version.txt`, `SHA256SUMS`, `install.sh`, `install.ps1`.
- Never print secrets. Do not commit `.env`, local databases, or build output.
- Markdown has no column limit: keep paragraphs on one line.

## Generated files

Never edit by hand: `apps/web/dist/`, `apps/api/src/operad_studio/static/`, `dist/`, `*.db`, `node_modules/`, `.venv/`.

## Workflow

- Issues: short goal plus dependencies; no implementation details.
- Commits: focused, prefixed with `scope: ` or `type: `.
- Merge PRs with a **merge commit** only — no squash, no rebase.
- Keep `__version__` in sync with release tags. CI and release run on manual dispatch; publish from a `v*` tag.
- Test a release with `./scripts/build-release.sh`, then `./dist/install.sh --release --wheel dist/*.whl --home /tmp/operad --bin-dir /tmp/operad/bin`.
