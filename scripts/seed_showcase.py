"""Seed the disposable showcase app home in a source checkout."""

import argparse
import base64
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient
from operad_studio.paths import find_repo_root, get_paths, load_env_files, sqlite_url

PROJECTS = ("Showcase: Energy analysis", "Showcase: Pipeline errors")
CSV = "temperature,hours,energy\n18,4,22\n21,5,28\n24,3,24\n26,6,38\n29,7,45\n32,8,54\n"


def configure_showcase() -> Path:
    root = find_repo_root()
    if root is None:
        raise SystemExit("The showcase requires a source checkout.")
    home = root / ".operad-dev" / "showcase"
    if home.resolve() != home:
        raise SystemExit(f"The showcase path must not redirect: {home}")

    load_env_files()
    os.environ["OPERAD_STUDIO_HOME"] = str(home)
    for directory in (
        "DATA",
        "PROJECTS",
        "MODELS",
        "OUTPUTS",
        "CACHE",
        "LOGS",
        "CONFIG",
        "TOOLS",
    ):
        os.environ[f"OPERAD_STUDIO_{directory}_DIR"] = ""
    paths = get_paths()
    for path in map(Path, paths.as_dict().values()):
        if path.resolve() != path:
            raise SystemExit(f"The showcase path must not redirect: {path}")
    for path in home.rglob("*"):
        if path.is_symlink() or path.is_junction():
            raise SystemExit(f"The showcase path must not redirect: {path}")
    os.environ["DATABASE_URL"] = sqlite_url(paths.db_file)
    return home


def seed(client: TestClient) -> None:
    def api(path: str, body: dict | None = None):
        response = (
            client.get(f"/api{path}")
            if body is None
            else client.post(f"/api{path}", json=body)
        )
        response.raise_for_status()
        return response.json()

    def project_with_file(name: str) -> tuple[str, str]:
        project_id = api("/projects", {"name": name})["id"]
        file_id = api(
            f"/projects/{project_id}/data-files",
            {
                "name": "energy.csv",
                "content": base64.b64encode(CSV.encode()).decode(),
            },
        )["id"]
        return project_id, file_id

    def pipeline(
        project_id: str,
        file_id: str,
        name: str,
        outputs: list[tuple],
        *,
        wired: bool = True,
    ):
        blocks = [
            {
                "id": "source",
                "block": "data.load_csv",
                "config": {"file_id": file_id},
                "position": {"x": 0, "y": 100},
            }
        ]
        links = []
        for index, (block_id, config) in enumerate(outputs, 1):
            instance = f"output_{index}"
            blocks.append(
                {
                    "id": instance,
                    "block": block_id,
                    "config": config,
                    "position": {"x": 320, "y": (index - 1) * 180},
                }
            )
            if wired:
                links.append(
                    {
                        "source": {"block": "source", "port": "data"},
                        "target": {"block": instance, "port": "data"},
                    }
                )
        return api(
            f"/projects/{project_id}/pipelines",
            {
                "name": name,
                "definition": {"name": name, "blocks": blocks, "links": links},
            },
        )["id"]

    duplicates = set(PROJECTS).intersection(
        project["name"] for project in api("/projects")
    )
    if duplicates:
        raise SystemExit(
            f"Showcase project already exists: {', '.join(sorted(duplicates))}"
        )

    project_id, file_id = project_with_file(PROJECTS[0])
    scatter = ("viz.scatter", {"x_col": "temperature", "y_col": "energy"})
    histogram = ("viz.histogram", {"column": "energy", "bins": 5})
    train = ("model.train", {"target": "energy"})
    examples = [
        ("Energy overview", [scatter, histogram]),
        ("Train an energy predictor", [train]),
        ("Correlation matrix", [("viz.correlation_heatmap", {})]),
        ("Energy distribution", [histogram]),
        ("Model and chart", [train, scatter]),
    ]
    runs = []
    for index, (name, outputs) in enumerate(examples):
        pipeline_id = pipeline(project_id, file_id, name, outputs)
        for _ in range(2 if index == 0 else 1):
            runs.append(
                (
                    name,
                    api("/runs", {"pipeline_id": pipeline_id})["run_id"],
                    "succeeded",
                )
            )

    project_id, file_id = project_with_file(PROJECTS[1])
    pipeline(project_id, file_id, "Missing connection", [train], wired=False)
    for name, outputs in [
        ("Unknown training target", [("model.train", {"target": "missing_target"})]),
        ("Unknown chart column", [("viz.histogram", {"column": "missing_column"})]),
    ]:
        pipeline_id = pipeline(project_id, file_id, name, outputs)
        runs.append(
            (name, api("/runs", {"pipeline_id": pipeline_id})["run_id"], "failed")
        )

    for name, run_id, expected in runs:
        deadline = time.monotonic() + 60
        while (status := api(f"/runs/{run_id}")["status"]) in {"pending", "running"}:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"{name}: run {run_id} did not finish")
            time.sleep(0.25)
        if status != expected:
            raise RuntimeError(
                f"{name}: run {run_id} ended as {status}, expected {expected}"
            )
        print(f"{name}: {status}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    home = configure_showcase()

    # These modules capture database settings on import.
    from operad_studio.api.main import create_app
    from operad_studio.migrations.runner import migrate

    migrate()
    with TestClient(create_app()) as client:
        seed(client)
    print(f"Showcase home: {home}")


if __name__ == "__main__":
    main()
