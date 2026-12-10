# Operad Studio

Operad Studio is a local app for building data and machine learning pipelines on a visual canvas. Connect blocks to load and prepare data, train and compare models, and inspect predictions, metrics, and plots.

- Load CSV, JSON, or Excel files, or prepare image and text data for PyTorch blocks.
- Train scikit-learn and PyTorch models and reuse fitted models and other artifacts in later pipelines.
- Follow runs with per-block progress and logs, and rerun a saved pipeline snapshot.

Studio is designed for one person on their own machine. The browser connects to a local server, and projects, data, and results stay on disk.

## Install

The [developer preview (`0.0.0-dev`)](https://github.com/fstt-collabs/operad-studio/releases/tag/v0.0.0-dev) includes the app and the `operad` command. The installer sets up Python and the app dependencies; Node.js is only needed for development.

**Linux and macOS (Apple Silicon, macOS 14+)**

```sh
curl -fsSL https://github.com/fstt-collabs/operad-studio/releases/download/v0.0.0-dev/install.sh | bash
```

Current PyTorch dependencies target Apple Silicon on macOS; Intel Mac installs aren't supported by the documented release setup.

**Windows (PowerShell)**

```powershell
irm https://github.com/fstt-collabs/operad-studio/releases/download/v0.0.0-dev/install.ps1 | iex
```

Run either command in a terminal to answer installer prompts. To pass options on Windows, download `install.ps1` from the release and run it as a file.

## Start

Run `operad start`, then open <http://127.0.0.1:8000>. Create a project and upload a CSV. On the canvas, add a CSV loader, select your file, connect it to a visualization or preprocessing block, and run the pipeline to inspect the results.

If `operad` isn't found, open a new terminal or add the installer's launcher directory to `PATH`: `~/.local/bin` on Linux and macOS, or `%LOCALAPPDATA%\operad-studio\bin` on Windows.

Run `operad doctor` to check the installation or `operad paths` to find your data.

## Update

The **About** button shows when a newer stable release is available and opens its release notes. You can also run `operad update --check` to read the notes in your terminal. Updates come from GitHub’s public stable release feed; re-publishing the same preview version won’t trigger a notification.

Stop the app with Ctrl+C, then run `operad update` and `operad start`. In a terminal, the updater offers to back up and update, update without a backup, or cancel. For scripts, `operad update --backup` creates a ZIP first and `operad update --yes` updates without prompting. Updates keep your data and never reset it. If `operad update` isn't available yet, rerun the release installer using the same install directories.

If the installer finds an incompatible database, it offers to back up and reset, reset without a backup, or keep your data and stop (the default). Reset rebuilds the installation and deletes local projects, datasets, models and outputs. A backup saves those files and the SQLite database as a `.bak.zip` in the app home's `backups` directory. To keep your current installation and start fresh alongside it, use a new app home (`--home` on Linux and macOS, `-AppHome` on Windows).

For scripted installs, use `--non-interactive` (Linux/macOS) or `-NonInteractive` (Windows) to suppress the prompt. To explicitly request a clean reinstall, stop Studio and use `--reset --backup` or `-Reset -Backup`. Omit the backup flag only if you don't need a copy of the old data.

If an interrupted install leaves a damaged runtime, rerun the installer. You can replace the runtime and keep the old runtime files aside, remove them after a successful reinstall, or press Enter to stop. This repair keeps projects, data, models, outputs, and backups. To replace the runtime and keep the old files without a prompt, use `--repair` (Linux/macOS) or `-Repair` (Windows).

## Connect an agent

Start Studio, then configure your MCP client to launch `operad mcp` as a **stdio** server. Use the full launcher path if the client doesn't inherit your terminal's `PATH`.

```json
{
  "mcpServers": {
    "operad-studio": {
      "command": "operad",
      "args": ["mcp"]
    }
  }
}
```

Open **Agents** (the plug icon in the sidebar) to see connections, tool activity, and client configuration. Access is read-only by default. Add `--allow-write` to let the agent edit projects and pipelines and manage runs. Permanent deletion and pruning also require `--allow-destructive`. If Studio uses a different API port, pass `--url http://127.0.0.1:YOUR_PORT`.

If an agent saves a newer version of an open pipeline, the canvas keeps your draft and blocks overwriting the saved version. Use **Load latest** to open the saved version, or **Duplicate draft** to keep your edits in a separate pipeline.

Try: “Find the CSV loader and show me the input columns in my project.”

## Move projects and pipelines

On the Projects page, choose **Export project** from a project's menu to download a ZIP of its saved pipelines and data files. **Import project** restores the ZIP as a separate project and reconnects file inputs. Run history and generated artifacts are not part of the ZIP. If a pipeline loads a generated artifact, rerun the producer and select the new artifact. File IDs embedded inside a dataset, such as an image index, need to be updated separately.

Use **Export definition** and **Import definition** in the pipeline menu to move a single canvas as JSON. Older unversioned JSON still opens. Review missing inputs and block version changes before running. When an existing pipeline shows **Review block versions** after an update, check its settings and results, then use **Record current versions** and save. This records your review without rewriting the graph.

You can also drop a project ZIP on the Projects page or a pipeline JSON file on the canvas. The import dialog opens with the file selected for review.

## Uninstall

Run `operad uninstall --dry-run` to see what would be removed. `operad uninstall` removes the app and keeps your data. Add `--data` to also remove the managed projects, datasets, models, outputs, logs, and configuration. ZIP backups are kept either way.

## Development

Install [uv](https://docs.astral.sh/uv/), Node.js 22+, and [just](https://github.com/casey/just) 1.56+. From the repository root:

```sh
just setup
just dev
```

Open the [web UI](http://127.0.0.1:5173) or the [API reference](http://127.0.0.1:8000/api/docs). The frontend lives in [`apps/web`](apps/web); the FastAPI backend, SQLite migrations, and `operad` CLI live in [`apps/api`](apps/api). For Docker development, run `just up` and `just dev-docker`, then use the printed addresses.

If an older local database blocks `just setup`, run `./scripts/install.sh --source` (Linux/macOS) or `.\scripts\install.ps1 -Source` (Windows). The source installer offers the same reset prompt before rebuilding the development environment and starting with a fresh database.

Run `just check` and `just test` before submitting changes. `just --list` shows all recipes.

Run `just seed-showcase --serve` to open isolated examples with completed runs: handwritten digit recognition with PCA and model comparison, and bike rental demand with regression rankings and residual plots. See the [example dataset sources](scripts/showcase/fixtures/README.md).

When changing a block's ports, configuration, or execution semantics incompatibly, bump its catalog version so saved pipelines can flag the change. The project ZIP and pipeline JSON format versions are separate from block versions.

Build release assets with `just release` (Bash; use WSL or CI on Windows). To publish, match the [package version](apps/api/src/operad_studio/__init__.py) to the `v*` tag and dispatch the [Release workflow](.github/workflows/release.yml) from that tag.

## License

Operad Studio is licensed under the [GNU Affero General Public License v3.0](LICENSE). See [Copyright](COPYRIGHT.md) and [Third-party notices](THIRD_PARTY_NOTICES.md).
