set dotenv-load
# `[windows]` on settings needs just 1.56. Keep the Unix shell strict and use
# cmd.exe on Windows so native dev needs neither WSL nor Git Bash.
set minimum-version := "1.56.0"

[unix]
set shell := ["bash", "-euo", "pipefail", "-c"]

[windows]
set shell := ["cmd.exe", "/d", "/s", "/c"]

default: help

# List recipes.
help:
    @just --list

# Create the host Python and Node environments and apply migrations.
setup:
    uv run --project apps/api python scripts/dev.py setup

# Apply database migrations (dev only).
db-migrate:
    uv run --project apps/api python scripts/dev.py migrate

# Show the configured SQLite database and its migration state (dev only).
db-status:
    uv run --project apps/api python scripts/db_status.py

# Save a consistent SQLite backup under an explicit directory (dev only).
db-backup destination:
    uv run --project apps/api python scripts/db_backup.py -- "{{destination}}"

# Delete the local SQLite database so migrations start fresh (dev only).
db-wipe *args:
    uv run --project apps/api python scripts/db_wipe.py {{ trim_start_match(args, "-- ") }}

# Run Vite and the API with reload on the host.
dev *args:
    uv run --project apps/api python scripts/dev.py dev {{ trim_start_match(args, "-- ") }}

# Create the container dependencies and apply migrations.
setup-docker:
    docker compose run --rm dev uv run --project apps/api python scripts/dev.py setup

# Serve the built app from one process on the host.
start *args:
    uv run --project apps/api operad start {{ trim_start_match(args, "-- ") }}

# Run the Python test suite.
test:
    uv run --project apps/api pytest apps/api/tests

# Lint and typecheck everything.
check:
    uv run --project apps/api ruff check apps/api scripts
    uv run --project apps/api ruff format --check apps/api scripts
    uv run --project apps/api pyright --project "{{justfile_directory()}}/apps/api/pyproject.toml"
    uv run --project apps/api pyright scripts
    npm --prefix apps/web run lint
    npm --prefix apps/web run typecheck

# Lint and typecheck inside the development container.
check-docker:
    docker compose run --rm dev uv run --project apps/api ruff check apps/api scripts
    docker compose run --rm dev uv run --project apps/api ruff format --check apps/api scripts
    docker compose run --rm dev pyright --project /workspace/apps/api/pyproject.toml
    docker compose run --rm dev uv run --project apps/api pyright scripts
    docker compose run --rm dev npm --prefix apps/web run lint
    docker compose run --rm dev npm --prefix apps/web run typecheck

# Format Python sources.
format:
    uv run --project apps/api ruff format apps/api scripts
    uv run --project apps/api ruff check --fix apps/api scripts

# Format Python sources inside the development container.
format-docker:
    docker compose run --rm dev uv run --project apps/api ruff format apps/api scripts
    docker compose run --rm dev uv run --project apps/api ruff check --fix apps/api scripts

# Build the web UI into apps/web/dist.
build-web:
    npm --prefix apps/web run build

# Build the web UI inside the development container.
build-web-docker:
    docker compose run --rm dev npm --prefix apps/web run build

# Build the release wheel and installers into dist/.
[unix]
release:
    ./scripts/build-release.sh

# The release builder is a bash script; run it from WSL or CI on Windows.
[windows]
release:
    @echo Release builds are not available natively on Windows; run scripts/build-release.sh from WSL or CI. >&2
    @exit /b 1

# Install from this checkout and write a launcher.
[unix]
install:
    ./scripts/install.sh --source

[windows]
install:
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1 -Source

# Build the development image (only after Dockerfile or toolchain changes).
docker-build:
    docker compose build

# The image is reused; Compose builds it only when it does not exist yet.

# Start the development container in the background and wait until it is ready.
# Host-side `uv`/`npm` commands can replace the directories that hold the
# nested dependency volumes, detaching the mounts while `docker inspect` still
# lists them. Recreate the container if that happens.
up:
    docker compose up -d
    docker compose exec -T dev mountpoint -q /workspace/apps/api/.venv && docker compose exec -T dev mountpoint -q /workspace/apps/web/node_modules || docker compose up -d --force-recreate
    docker compose up -d --wait
    @echo Web host address:
    @docker compose port dev 5173
    @echo API host address:
    @docker compose port dev 8000

# Stop and remove the development container (volumes are kept).
down:
    docker compose down

# Follow container logs.
logs:
    docker compose logs -f

# Open a shell in the development container.
shell:
    docker compose exec dev bash

# Run Vite and the API inside the development container.
dev-docker *args: up
    docker compose exec dev uv run --project apps/api python scripts/dev.py dev --host 0.0.0.0 {{ trim_start_match(args, "-- ") }}

# Run the Python test suite inside the development container.
test-docker:
    docker compose run --rm dev uv run --project apps/api pytest apps/api/tests

# Show the resolved data layout.
paths:
    uv run --project apps/api operad paths

# Show the resolved data layout inside the development container.
paths-docker:
    docker compose run --rm dev operad paths
