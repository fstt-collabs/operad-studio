# Operad Studio

Operad Studio is a visual tool for building data and machine learning pipelines. Connect blocks to load and transform data, train models, and visualize results. The app runs in your browser and keeps your projects and data on your machine.

## Install

The installer sets up the app and the `operad` command from the public `v0.0.0-dev` preview. You don't need a GitHub account or a separate Python or Node.js installation.

**Linux and macOS (Apple Silicon, macOS 14+)**

```sh
curl -q -fsSL https://github.com/fstt-collabs/operad-studio/releases/download/v0.0.0-dev/install.sh -o install.sh &&
  bash ./install.sh --release --version 0.0.0-dev
```

Current PyTorch dependencies target Apple Silicon on macOS; Intel Mac installs aren't supported by the documented release setup.

**Windows (PowerShell)**

```powershell
Invoke-WebRequest https://github.com/fstt-collabs/operad-studio/releases/download/v0.0.0-dev/install.ps1 -OutFile install.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\install.ps1 -Release -Version 0.0.0-dev
```

## Start

Run `operad start`, then open <http://127.0.0.1:8000>. Create a project, add a data file, and build a pipeline by connecting blocks.

If `operad` isn't found, open a new terminal or add the installer's launcher directory to `PATH`: `~/.local/bin` on Linux and macOS, or `%LOCALAPPDATA%\operad-studio\bin` on Windows.

Run `operad doctor` to check the installation or `operad paths` to find your data.

## Update

The app’s About button indicates when a newer release is available. The notification opens the notes from that GitHub release. You can also run `operad update --check` to read the notes in your terminal. Update checks and downloads are anonymous and require a public release.

Stop the app with Ctrl+C, then run `operad update` and `operad start`. The update keeps your app home and launcher directory and applies database migrations. If `operad update` isn't available yet, rerun the latest release installer using the same install directories.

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

Open **Agents** (the plug icon in the sidebar) to see live connections, tool activity, and the client configuration. Access is read-only by default. Add `--allow-write` to let the agent create projects, import small datasets, edit pipelines, submit or cancel runs, and pin artifacts. Permanent deletion and pruning require both `--allow-write` and `--allow-destructive`; deletion tools confirm the target ID and pruning uses a fresh cleanup preview token. If Studio uses a different API port, pass `--url http://127.0.0.1:YOUR_PORT`. When developing with Vite, use the API port rather than the frontend port.

If an agent saves a newer version of an open pipeline, the canvas keeps your draft and blocks overwriting the saved version. Use **Load latest** to open the saved version, or **Duplicate draft** to keep your edits in a separate pipeline.

Try: “Find the CSV loader and show me the input columns in my project.” In write mode an agent can also validate and run a graph, inspect logs and results, and replay a saved run snapshot. Runs continue if the agent disconnects. Use a new `request_key` for each intended run and reuse it to retry the same submission without starting another run. List tools with `next_offset` can be continued using that value and the same filters.

## Uninstall

Run `operad uninstall` to remove the app and keep your data. Use `operad uninstall --data` to also delete local projects and outputs.

## Development

Install [uv](https://docs.astral.sh/uv/), Node.js 22+, and [just](https://github.com/casey/just) 1.56+. From the repository root:

```sh
just setup
just dev
```

Open the [web UI](http://127.0.0.1:5173) or the [live API reference](http://127.0.0.1:8000/api/docs). For Docker development, run `just up` and `just dev-docker`, then use the printed addresses.

Run `just check` and `just test` before submitting changes. `just --list` shows all recipes.

Run `just seed-showcase --serve` to open an isolated set of example projects with completed runs. For a clean screenshot workspace, pass `--home` with a new directory.

- **Seed: Handwritten digit recognition → Compare digit classifiers after PCA** learns a 24-component projection from the training images, applies it to the held-out images, and compares SVM and random forest by macro F1. The project also saves a PyTorch checkpoint in one pipeline and reloads it in another to score 360 held-out images.
- **Seed: Bike sharing demand → Compare daily bike rental models** compares three regressors on the latest 183 days of [Capital Bikeshare data](https://doi.org/10.24432/C5W894). It excludes the counts that sum to the target, exports rankings by mean absolute error, and plots gradient boosting residuals on the held-out days.

Open a ranking under **Artifacts** to preview or download the CSV. In **Export dataset**, select **Project** instead to make the result available under **Data Files** for another pipeline.

Build release assets with `just release` (Bash; use WSL or CI on Windows). To publish, match the [package version](apps/api/src/operad_studio/__init__.py) to the `v*` tag and dispatch the [Release workflow](.github/workflows/release.yml) from that tag.
