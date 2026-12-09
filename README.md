# Operad Studio

Operad Studio is a visual tool for building data and machine learning pipelines. Connect blocks to load and transform data, train models, and visualize results. The app runs in your browser and keeps your projects and data on your machine.

## Install

The installer sets up the app and the `operad` command. You don't need to install Python or Node.js first.

**Linux and macOS**

```sh
curl -fsSL https://github.com/fstt-collabs/operad-studio/releases/latest/download/install.sh | bash
```

**Windows (PowerShell)**

```powershell
irm https://github.com/fstt-collabs/operad-studio/releases/latest/download/install.ps1 | iex
```

## Start

Run `operad start`, then open <http://127.0.0.1:8000>. Create a project, add a data file, and build a pipeline by connecting blocks.

If `operad` isn't found, open a new terminal or add the installer's launcher directory to `PATH`: `~/.local/bin` on Linux and macOS, or `%LOCALAPPDATA%\operad-studio\bin` on Windows.

Run `operad doctor` to check the installation or `operad paths` to find your data.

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
