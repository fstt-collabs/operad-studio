# Agent guide

Operad Studio is a local-first, single-user data pipeline studio. This
repository is deliberately a **scaffold**: the platform foundation exists, but
projects, files, pipeline execution, and artifacts are not implemented.

## Scope

- Keep the app local and single-user. Do not add accounts, auth, cloud sync, or
  telemetry.
- Do not add domain CRUD, a pipeline canvas, or an execution engine unless the
  task explicitly asks for it. The initial Alembic revision is empty on purpose.
- Docker is a development environment only. Native releases are the production
  path. Do not add a production Compose/Docker deployment.
- Do not copy code from `../operad-studio-bak`; it is reference only.

## Layout

```text
apps/api/src/operad_studio/
  api/              FastAPI app, settings, SQLAlchemy, routers
  blocks/           block contracts, port types, and registry
  cli/              `operad` command and process management
  migrations/       Alembic environment and revisions
  paths.py          platform data layout and env overrides
  pipelines/        pipeline definitions, validation, wiring, and execution
apps/api/tests/     pytest suite
apps/web/           Vite + React + TypeScript SPA
scripts/            native installers and release builder
docker/             development image and entrypoint
```

## Commands

Prefer `just` when available:

```bash
just setup        # uv sync + npm ci + migrations
just dev          # host Vite + API
just check        # Ruff, pyright, frontend lint/typecheck
just test         # pytest
just release      # build dist/ assets
just setup-docker # dependencies + migrations in the container
just dev-docker   # the same dev loop in the container
```

Direct equivalents:

```bash
uv sync --project apps/api --frozen
(cd apps/api && uv run pytest)
(cd apps/api && uv run ruff check . && uv run ruff format --check .)
(cd apps/api && uv run pyright)
npm --prefix apps/web ci --include=dev
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
```

The native and container workflows are independent. The container mounts the
checkout at `/workspace` and keeps `apps/api/.venv` and `apps/web/node_modules`
in named volumes, so it neither uses nor creates host environments. Container
development happens inside the container (`just dev-docker` or a VS Code dev
container); the host workflow uses the host environments. The two also have
separate app data (the `operad-home` volume vs. the host app home), and both
bind ports 8000/5173, so run one dev server at a time.

The `justfile` is cross-platform: Unix recipes run under `bash`, Windows
recipes under `cmd.exe`. Keep host recipes to one command per line, gate shell
scripts with `[unix]`/`[windows]`, and do not add host-side `bash -c`.

`just up` reuses the existing image. Run `just docker-build` only after changing
`docker/Dockerfile` or a toolchain version: dependency changes are resynced from
the lockfiles by `docker/entrypoint.sh` on the next start.

## Conventions

### Python

- Python 3.13+; `from __future__ import annotations` in modules that use modern
  annotations.
- Ruff is the source of truth: line length 100, double quotes, import sorting,
  `py313` target.
- Keep CLI code dependency-light; it must run before the app venv exists.
- Resolve filesystem locations through `operad_studio.paths.get_paths()` rather
  than hard-coding platform paths.
- Register new SQLAlchemy tables on `operad_studio.api.db.Base` so Alembic
  autogenerate sees them. Add a real migration when models land.
- API versioning is not used yet. Routes live under `/api`; `/api` must never
  fall through to the SPA.
- Tests use a temporary `OPERAD_STUDIO_HOME` and database from
  `tests/conftest.py`. Keep tests independent of the developer's real data.

### TypeScript / React

- Strict TypeScript, no `any`, explicit prop types.
- Keep API calls in `src/api/client.ts`; keep shared response types in
  `src/api/types.ts`.
- The SPA is served from the same origin as the API in production, and Vite
  proxies `/api` in development. Do not hard-code an API host.
- Keep the shell responsive and support light/dark color schemes.

### Shell / installers

- `scripts/install.sh` and `scripts/install.ps1` are dual-mode: a checkout
  installs from source; a standalone copy installs a release wheel.
- Keep the two installers behaviorally aligned: same flags, same app-home
  layout, same launcher names, same migration step.
- Release asset names are a contract:
  `operad_studio-<version>-py3-none-any.whl`, `version.txt`, `SHA256SUMS`,
  `install.sh`, `install.ps1`.
- Never print secrets. Do not commit `.env`, local databases, or build output.

## Generated files

These are generated and ignored; do not edit them by hand:

- `apps/web/dist/`
- `apps/api/src/operad_studio/static/`
- `dist/`
- `*.db`, `node_modules/`, `.venv/`

To test a release locally, run `./scripts/build-release.sh`, then install the
wheel with `./dist/install.sh --release --wheel dist/*.whl --home /tmp/operad
--bin-dir /tmp/operad/bin`.

## Issues

Keep issue bodies minimal: a short statement of the goal, plus dependencies if
there are any. Leave implementation details — classes, schemas, file names,
and step-by-step designs — to the work itself.

## Commit messages

Keep commits focused; do not mix scaffold refactors with domain features.

Prefix the subject with a scope or a change type, followed by `: `. The scope
names where the change lives, for example `server`, `web`, `shared`, `infra`,
`docs`, `compose`, or `deps`. Or it names a type of change, when that reads
better, for example `fix`, `feat`, `chore`, `refactor`, `test`, or `perf`.
Either is fine, and either can be omitted when the change is obvious from the
subject alone.

```text
fix: found bug in server
server: fixed bug in session lookup
web: adjusted style on the sign-in card
feat: added function to migrate pending migrations
docs: recorded the pgvector ordering trap
infra: pinned pgadmin so two machines agree
```

## Merge policy

Merge pull requests with a **merge commit** — GitHub's "Create a merge commit"
option, equivalent to `git merge --no-ff` locally.

This keeps every commit from the pull request in the history and adds one merge
commit per pull request. The merge commit is the divider that marks where the
pull request landed, so `git log --graph` shows both the individual commits and
the pull-request boundaries.

- Do not **squash and merge**: it collapses the pull request into one commit and
  loses the individual steps.
- Do not **rebase and merge**: it produces a linear history with no merge
  commit, so there is no divider. Rebasing before the merge adds nothing here
  and only rewrites commit hashes.

## Commit and release

- Keep `__version__` in `apps/api/src/operad_studio/__init__.py` in sync with
  release tags (`v0.1.0` ↔ `0.1.0`).
- CI runs Python lint/tests, frontend lint/typecheck/build, a Docker build, and
  a release-install smoke test.
- CI and release workflows run only on manual dispatch. To publish, dispatch
  the Release workflow from a `v*` tag.
