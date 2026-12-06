# Operad Studio

A local-first visual data pipeline studio: build DAG pipelines of blocks around scikit-learn in a local web app.

## Install

One command installs the app, its Python environment, the web UI, and the `operad` command. Python and Node.js are not required on your machine.

Linux / macOS:

```bash
curl -fsSL https://github.com/fstt-collabs/operad-studio/releases/latest/download/install.sh | bash
```

Windows (PowerShell):

```powershell
irm https://github.com/fstt-collabs/operad-studio/releases/latest/download/install.ps1 | iex
```

The installer downloads its own `uv` and Python into the app home, installs the release wheel, applies database migrations, and writes an `operad` launcher. Add the launcher directory to `PATH` if it is not already there: `~/.local/bin` on Linux/macOS, or the `bin` folder inside the app home on Windows.

Start the app and open <http://127.0.0.1:8000>:

```bash
operad start
operad doctor   # check the install
operad paths    # show the data directories
```

The installer accepts `--version`, `--home`, and `--bin-dir`. By default data lives in `~/.local/share/operad-studio` (Linux/WSL), `~/Library/Application Support/operad-studio` (macOS), or `%LOCALAPPDATA%\operad-studio` (Windows).

### Uninstall

```bash
operad uninstall          # removes the app, keeps your data
operad uninstall --data   # also removes projects, models, outputs, and logs
```

The same command works on Windows. A standalone script is also published with each release:

```bash
curl -fsSL https://github.com/fstt-collabs/operad-studio/releases/latest/download/uninstall.sh -o uninstall.sh
bash uninstall.sh --dry-run
bash uninstall.sh --data
```

Uninstalling only removes paths recorded in the install marker and the launcher. If you overrode directories with `OPERAD_STUDIO_*_DIR`, remove those yourself.

## Development

The built-in blocks live in `apps/api/src/operad_studio/blocks`; [how to add a block](docs/how-to-add-a-block.md) covers definitions, runners, registration, and tests.

### Requirements

- Python 3.13+ (3.14 is used in CI and the container; uv can install it)
- [uv](https://docs.astral.sh/uv/)
- Node.js 22+ (26.x is used in CI and the container); npm is bundled with Node
- [just](https://github.com/casey/just) 1.56+ (optional, but the commands below use it)
- Docker 24+ with Compose v2 (optional, for the container workflow)

### Native workflow

The web workspace uses npm on the host and in the container. Run from the repository root:

```bash
just setup     # uv sync, npm ci, migrations
just dev       # Vite and uvicorn with reload
```

- Web: <http://127.0.0.1:5173>
- API docs: <http://127.0.0.1:8000/api/docs> (route summary in [docs/api.md](docs/api.md))

#### Windows

The native workflow runs in PowerShell or `cmd.exe`; it does not need WSL, Git Bash, or a separate Python install. Install uv, Node.js 22+, and just 1.56+, then run the same recipes:

```powershell
just setup
just dev
```

`uv` installs the Python version pinned in `apps/api/.python-version`. If you only have the uv binary that `scripts\install.ps1` downloaded, it lives under `%LOCALAPPDATA%\operad-studio\tools`; add that directory to `PATH` or install uv separately so the recipes can find it.

Native Windows uses the operating system file watchers, so `just dev` does not need `--polling`.

Without `just`:

```bash
uv run --project apps/api python scripts/dev.py setup
uv run --project apps/api python scripts/dev.py dev
```

Pass flags through with `--` (the same works in PowerShell and `cmd.exe`):

```bash
just dev -- --polling
just dev -- --api-port 8001 --web-port 5174
```

Native Windows and macOS use the OS file watchers, so they do not need polling. Use `--polling` (or `OPERAD_STUDIO_POLLING=1`) only when events do not propagate, such as Docker/WSL bind mounts, network shares, or OneDrive-synced checkouts.

### Container workflow

The container is for development only. It mounts the checkout at `/workspace` and mounts named volumes over `apps/api/.venv` and `apps/web/node_modules`.

The dependencies live only inside those volumes. The container does not use or create the host `.venv`/`node_modules`, and the host cannot use the container's dependencies. The two workflows also keep separate app data (`operad-home` volume vs. the host app home), so a database created in one is not visible in the other. Docker assigns available loopback ports on the host, so the container and native dev servers can run at the same time.

On Windows, Docker Desktop must be running with the WSL 2 backend because the development image is Linux. This applies only to the container workflow; the native workflow above does not use Docker or WSL.

```bash
just up          # start the container and wait until it is ready
just dev-docker  # run Vite and uvicorn inside the container
just down        # stop the container (volumes are kept)
```

`just up` reuses the existing image; Compose builds it when it is missing. Rebuild it explicitly with `just docker-build` after changing `docker/Dockerfile`, `compose.yaml`, or a toolchain version. Dependency changes do not need a rebuild: `docker/entrypoint.sh` resyncs the named volumes when `uv.lock` or `package-lock.json` changes.

Equivalent without `just`:

```bash
docker compose up -d --wait
docker compose port dev 5173
docker compose port dev 8000
docker compose exec dev uv run --project apps/api python scripts/dev.py dev --host 0.0.0.0
docker compose down
```

Use the host addresses printed by `just up`, `just dev-docker`, or `docker compose port`: open `http://<web-address>` for Vite and `http://<api-address>/api/docs` for the API docs. The addresses can change when Docker recreates the container. `--host 0.0.0.0` is required inside the container for the published ports to work.

The image ships the tools used while developing: `git` with `ssh`, `jq`, `sqlite3`, `nano`, `file`, `lsof`, and a C toolchain. Extend `docker/Dockerfile` and rebuild instead of installing packages into a running container, since those changes are lost when it is recreated.

Container recipes mirror the native ones:

| Native | Container |
| --- | --- |
| `just setup` | `just setup-docker` |
| `just dev` | `just dev-docker` |
| `just test` | `just test-docker` |
| `just check` | `just check-docker` |
| `just format` | `just format-docker` |
| `just build-web` | `just build-web-docker` |
| `just paths` | `just paths-docker` |

`just shell` opens a shell in the container. `docker compose down -v` also deletes the named volumes (venv, `node_modules`, app data, caches).

#### VS Code dev container

Reopen the checkout in the included dev container. It uses the same `compose.yaml` `dev` service, forwards ports 8000 and 5173, and syncs the dependencies and applies migrations after creation.

Start the dev loop from a terminal in the container:

```bash
uv run --project apps/api python scripts/dev.py dev --host 0.0.0.0
```

### Showcase projects

Run the showcase from a source checkout with the Python and web dependencies installed:

```sh
just seed-showcase --serve
```

Omit `--serve` to seed the database and exit. The default home is `.operad-showcase` in the checkout. Pass `--home <directory>` to use a separate empty directory or reopen one created by this command. The showcase has its own database, files, outputs, and settings. Reruns reuse matching records and run history. Stop the showcase server before discarding its home.

The showcase contains 20 projects:

- **Seed: Energy analysis** explores charts, evaluates a regression model on a held-out set, and reuses the saved model to export predictions.
- **Seed: Delivery analysis** scales features, evaluates a classifier, and includes a distance histogram.
- **Seed: Pipeline errors** has two invalid drafts and two valid graphs with recorded runtime failures.
- **Seed: Test blocks** has ordered repeatable inputs, a completed short timer, and a 30-second timer to start or cancel manually.
- **Seed: Empty 01–16** fill the rest of the first projects page and continue onto the second.

The Test category is hidden from the block library and quick commands by default. Saved pipelines using Test blocks can still open and run. For local development or browser tests, set `OPERAD_STUDIO_SHOW_TEST_BLOCKS=true` before starting the API. For the showcase, use `just seed-showcase --serve --show-test-blocks`.

To try queueing and cancellation, start the 30-second timer on two copies of the pipeline with the default one-worker setting. Cancel the queued run or stop the running one to let the next run start.

The equivalent command without Just is `uv run --project apps/api python -m scripts.seed_showcase --serve`. In Docker, run it from the dev service with `--host 0.0.0.0` instead of starting a second Vite or API process on the same ports. Use `--api-port` and `--web-port` to start a second native session on different ports.

### Checks

```bash
just check       # Ruff, frontend lint, typecheck
just test        # pytest
just format      # Ruff format and fix
just build-web   # build the SPA into apps/web/dist
```

Direct equivalents:

```bash
uv run --project apps/api ruff check apps/api scripts
uv run --project apps/api ruff format --check apps/api scripts
uv run --project apps/api pyright --project apps/api/pyproject.toml
uv run --project apps/api pyright scripts
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
uv run --project apps/api pytest apps/api/tests
npm --prefix apps/web run build
```

Use `just check-docker` and `just test-docker` to run the same checks in the container.

`just release` builds the wheel and installers into `dist/`. It uses the host toolchain and does not need Docker. The release builder is a bash script, so on Windows run it from WSL or CI instead.

### Configuration and data

Data lives outside the checkout, in the platform app home (see the defaults above). In the container, `OPERAD_STUDIO_HOME` points at `/home/app/.local/share/operad-studio`, backed by the `operad-home` volume.

```bash
operad paths             # print the resolved layout
operad paths --json      # machine-readable
operad paths --ensure    # create missing directories
```

Migrations run automatically on setup and start; use the dev-only `just db-migrate` task to apply them explicitly. See [docs/database.md](docs/database.md) for the development database reset command.

Every directory can be overridden with an `OPERAD_STUDIO_*_DIR` environment variable. Copy `.env.example` to `.env.local` for local overrides; the native workflow reads `.env` and `.env.local`. For Compose, pass variables in the shell:

```bash
OPERAD_STUDIO_POLLING=1 just dev-docker
```

### Layout

```text
apps/api/        FastAPI app, CLI, migrations, tests
apps/web/        Vite + React SPA
docker/          development image and entrypoint
scripts/         installers and release builder
compose.yaml     development container
justfile         host and container recipes
```

### Troubleshooting

- `operad: command not found` — use `uv run --project apps/api operad ...`, or add the installer's bin directory to `PATH`.
- Port already in use — `just dev -- --api-port 8001 --web-port 5174`, or stop the process using the port.
- Container ports are not reachable — start the dev server with `just dev-docker`, which binds `0.0.0.0` inside the container.
- `just` reports `Could not find shell 'bash'` — update to just 1.56+; the justfile selects `cmd.exe` on Windows.
- Reload does not fire inside the container on a Windows/macOS bind mount — set `OPERAD_STUDIO_POLLING=1` before `just dev-docker`. Native Windows does not need polling.
- Container dependencies look stale — restart with `just up`; the entrypoint resyncs when the lockfiles change. Resetting everything with `docker compose down -v && just up` is the last resort: it deletes the container's venv, `node_modules`, and app data.
- `the image runs Python <x>, but apps/api/.python-version asks for <y>` — `apps/api/.python-version` moved ahead of the image. Rebuild it with `PYTHON_VERSION=<y> just docker-build`.
