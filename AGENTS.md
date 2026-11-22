# Agent guide

See [docs/vision.md](docs/vision.md) for the product idea — context, not a spec. This repo is still a scaffold.

## Don't

- Add domain CRUD, a canvas, or an execution engine unless the task explicitly asks. The first Alembic revision is empty on purpose.
- Add a production Compose/Docker deployment; containers are dev-only, native releases are production.
- Copy code from `../operad-studio-bak`; it is reference only.
- Hard-code platform paths; use `operad_studio.paths.get_paths()`.
- Let `/api` fall through to the SPA.
- Run native and container dev servers at once — same ports, separate environments and data.

## Do

- Keep CLI code dependency-light: it must run before the app venv exists.
- Register SQLAlchemy tables on `operad_studio.api.db.Base` so Alembic autogenerate sees them; add a real migration when models land.
- Keep `install.sh` and `install.ps1` behaviorally aligned: same flags, app-home layout, launchers, migration step.
- Keep host `justfile` recipes to one command per line (`bash` on Unix, `cmd.exe` on Windows); gate shell scripts with `[unix]`/`[windows]`. `just up` reuses the image — rebuild only after Dockerfile/toolchain changes.
- Strict TypeScript: no `any`, explicit prop types.
- Markdown: no hard wrapping; keep paragraphs on one line.

## Process

- Issues: short goal plus dependencies, no implementation details.
- Commits: focused, prefixed `scope: description`.
- Merge PRs with a **merge commit** only — no squash or rebase.
- Keep `__version__` in sync with release tags. CI and release run on manual dispatch; publish from a `v*` tag.
- Release asset names are a contract: `operad_studio-<version>-py3-none-any.whl`, `version.txt`, `SHA256SUMS`, `install.sh`, `install.ps1`. Smoke-test with `./scripts/build-release.sh` then `./dist/install.sh --release --wheel dist/*.whl --home /tmp/operad --bin-dir /tmp/operad/bin`.
