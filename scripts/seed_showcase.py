"""Seed the disposable showcase app home in a source checkout."""

import argparse
import base64
import hashlib
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path

from fastapi.testclient import TestClient
from operad_studio.paths import find_repo_root, get_paths, load_env_files, sqlite_url
from operad_studio.pipelines.models import (
    BlockInstance,
    CanvasPosition,
    Link,
    PipelineDefinition,
    PortRef,
)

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


@contextmanager
def showcase_session(home: Path):
    """Prevent this command and its optional dev server from sharing the home."""
    home.mkdir(parents=True, exist_ok=True)
    # SQLite releases the lock even if the command is killed. Use a separate
    # database so the seed runs and the dev server can write to app.db.
    with closing(sqlite3.connect(home / ".showcase-lock.sqlite", timeout=0)) as guard:
        try:
            guard.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            raise SystemExit(f"The showcase home is already in use: {home}") from None
        yield


class Showcase:
    def __init__(self, client: TestClient):
        self.client = client

    def api(self, method: str, path: str, body: dict | None = None):
        response = self.client.request(method, f"/api{path}", json=body)
        response.raise_for_status()
        return response.json()

    def project(self, name: str) -> str:
        path = "/projects"
        name = f"Seed: {name}"
        for record in self.api("GET", path):
            if record["name"] == name:
                return record["id"]
        return self.api("POST", path, {"name": name})["id"]

    def file(self, project: str, name: str, content: str) -> str:
        path = f"/projects/{project}/data-files"
        data = content.encode("utf-8")
        checksum = hashlib.sha256(data).hexdigest()
        for record in self.api("GET", path):
            if record["name"] != name:
                continue
            file_id = record["id"]
            response = self.client.get(f"/api/data-files/{file_id}/content")
            if response.status_code == 500 or record["checksum"] != checksum:
                raise RuntimeError(
                    f"Showcase fixture {name!r} no longer matches its seed data. "
                    "Restore the fixture or recreate the disposable showcase home."
                )
            response.raise_for_status()
            return file_id
        return self.api(
            "POST",
            path,
            {"name": name, "content": base64.b64encode(data).decode()},
        )["id"]

    def pipeline(self, project: str, definition: PipelineDefinition) -> str:
        path = f"/projects/{project}/pipelines"
        body = {
            "name": definition.name,
            "definition": definition.model_dump(mode="json"),
        }
        for record in self.api("GET", path):
            if record["name"] == definition.name:
                pipeline_id = record["id"]
                detail_path = f"/pipelines/{pipeline_id}"
                if self.api("GET", detail_path)["definition"] != body["definition"]:
                    self.api("PUT", detail_path, body)
                return pipeline_id
        return self.api("POST", path, body)["id"]

    def artifact(self, run_id: str, kind: str) -> str | None:
        for artifact in self.api("GET", f"/runs/{run_id}/artifacts"):
            if artifact["kind"] == kind:
                return artifact["id"]
        return None

    def previous_run(
        self, pipeline: str, expected: str, *, artifact_kind: str | None = None
    ) -> str | None:
        # User-created runs of edited drafts can also be linked to this pipeline.
        definition = self.api("GET", f"/pipelines/{pipeline}")["definition"]
        for record in self.api("GET", f"/runs?pipeline_id={pipeline}&limit=500"):
            if record["status"] != expected:
                continue
            run_id = record["id"]
            response = self.client.get(f"/api/runs/{run_id}/snapshot")
            if response.status_code == 404:
                continue
            response.raise_for_status()
            if response.json()["definition"] != definition:
                continue
            if (
                artifact_kind is None
                or self.artifact(run_id, artifact_kind) is not None
            ):
                return run_id
        return None

    def run(
        self,
        pipeline: str,
        expected: str = "succeeded",
        *,
        artifact_kind: str | None = None,
    ) -> str:
        previous = self.previous_run(pipeline, expected, artifact_kind=artifact_kind)
        if previous is not None:
            return previous
        run_id = self.api("POST", "/runs", {"pipeline_id": pipeline})["run_id"]
        deadline = time.monotonic() + 60
        while (record := self.api("GET", f"/runs/{run_id}"))["status"] in {
            "pending",
            "running",
        }:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Run {run_id} did not finish")
            time.sleep(0.15)
        if record["status"] != expected:
            raise RuntimeError(f"Run {run_id} expected {expected}: {record}")
        return run_id


def block(instance: str, kind: str, x: int, y: int = 0, **config) -> BlockInstance:
    return BlockInstance(
        id=instance, block=kind, config=config, position=CanvasPosition(x=x, y=y)
    )


def link(
    source: str, output: str, target: str, port: str, slot: str | None = None
) -> Link:
    return Link(
        source=PortRef(block=source, port=output),
        target=PortRef(block=target, port=port, slot=slot),
    )


def seed_delivery(showcase: Showcase) -> None:
    project = showcase.project("Delivery time")
    data = "distance,stops,minutes\n" + "".join(
        f"{distance},{distance % 4},{12 + 3 * distance + 2 * (distance % 4)}\n"
        for distance in range(2, 18)
    )
    source = block(
        "source",
        "data.load_csv",
        0,
        file_id=showcase.file(project, "deliveries.csv", data),
    )
    training = PipelineDefinition(
        name="Train and evaluate a delivery model",
        blocks=(
            source,
            block(
                "split", "data.train_test_split", 320, random_state=17, test_size=0.25
            ),
            block("train", "model.train", 640, target="minutes"),
            block("evaluate", "eval.regression_metrics", 960, 160, target="minutes"),
        ),
        links=(
            link("source", "data", "split", "data"),
            link("split", "train", "train", "data"),
            link("train", "model", "evaluate", "model"),
            link("split", "test", "evaluate", "data"),
        ),
    )
    model_kind = "sklearn.model"
    trained = showcase.run(
        showcase.pipeline(project, training), artifact_kind=model_kind
    )
    model = showcase.artifact(trained, model_kind)
    if model is None:
        raise RuntimeError(
            f"Delivery training run {trained} did not produce a model artifact"
        )

    prediction = PipelineDefinition(
        name="Predict with the saved delivery model",
        blocks=(
            source,
            block("artifact", "artifact.load", 0, 200, artifact_id=model),
            block("model", "model.load", 320, 200),
            block("predict", "model.predict", 640),
            block("export", "export.dataset", 960, name="delivery-predictions.csv"),
        ),
        links=(
            link("artifact", "artifact", "model", "artifact"),
            link("source", "data", "predict", "data"),
            link("model", "model", "predict", "model"),
            link("predict", "data", "export", "data"),
        ),
    )
    showcase.run(showcase.pipeline(project, prediction))

    scale = PipelineDefinition(
        name="Scale and chart delivery distances",
        blocks=(
            source,
            block("scale", "features.scale", 320, columns=["distance"]),
            block("chart", "viz.histogram", 640, column="distance", bins=5),
        ),
        links=(
            link("source", "data", "scale", "data"),
            link("scale", "data", "chart", "data"),
        ),
    )
    showcase.run(showcase.pipeline(project, scale))


def seed_test_blocks(showcase: Showcase) -> None:
    project = showcase.project("Test blocks")
    ordered = PipelineDefinition(
        name="Collect numbers with a prefix",
        blocks=(
            block("first", "test.number", 0, value=12),
            block("second", "test.number", 0, 160, value=34),
            block("prefix", "test.number", 0, 320, value=99),
            block("collect", "test.collect_numbers", 320, 160),
        ),
        links=(
            link("first", "value", "collect", "values", "first"),
            link("second", "value", "collect", "values", "second"),
            link("prefix", "value", "collect", "prefix"),
        ),
    )
    showcase.run(showcase.pipeline(project, ordered))
    for seconds in (5, 30):
        timer = PipelineDefinition(
            name=f"{seconds}-second pass-through timer",
            blocks=(
                block("number", "test.number", 0, value=42),
                block("timer", "test.sleep", 320, seconds=seconds),
                block("collect", "test.collect_numbers", 640),
            ),
            links=(
                link("number", "value", "timer", "value"),
                link("timer", "value", "collect", "values", "first"),
            ),
        )
        showcase.pipeline(project, timer)


def seed_energy(showcase: Showcase) -> None:
    energy = showcase.project("Energy analysis")
    source = block(
        "source", "data.load_csv", 0, file_id=showcase.file(energy, "energy.csv", CSV)
    )
    for name, output in (
        (
            "Energy overview",
            block("chart", "viz.scatter", 320, x_col="temperature", y_col="energy"),
        ),
        (
            "Energy distribution",
            block("chart", "viz.histogram", 320, column="energy", bins=5),
        ),
        (
            "Train an energy predictor",
            block("train", "model.train", 320, target="energy"),
        ),
    ):
        showcase.run(
            showcase.pipeline(
                energy,
                PipelineDefinition(
                    name=name,
                    blocks=(source, output),
                    links=(link("source", "data", output.id, "data"),),
                ),
            )
        )


def seed_errors(showcase: Showcase) -> None:
    errors = showcase.project("Pipeline errors")
    source = block(
        "source", "data.load_csv", 0, file_id=showcase.file(errors, "energy.csv", CSV)
    )
    for name, output, wired in (
        (
            "Missing connection",
            block("train", "model.train", 320, target="energy"),
            False,
        ),
        (
            "Unknown training target",
            block("train", "model.train", 320, target="missing_target"),
            True,
        ),
        (
            "Unknown chart column",
            block("chart", "viz.histogram", 320, column="missing_column"),
            True,
        ),
    ):
        pipeline = showcase.pipeline(
            errors,
            PipelineDefinition(
                name=name,
                blocks=(source, output),
                links=(link("source", "data", output.id, "data"),) if wired else (),
            ),
        )
        if wired:
            showcase.run(pipeline, "failed")

    showcase.pipeline(
        errors,
        PipelineDefinition(
            name="Chart connected to a dataset input",
            blocks=(
                source,
                block("chart", "viz.histogram", 320, column="energy"),
                block("train", "model.train", 640, target="energy"),
            ),
            links=(
                link("source", "data", "chart", "data"),
                link("chart", "plot", "train", "data"),
            ),
        ),
    )


def seed(client: TestClient, *, report: Callable[[str], None] = print) -> None:
    showcase = Showcase(client)
    for name, populate in (
        ("Energy analysis", seed_energy),
        ("Delivery time", seed_delivery),
        ("Pipeline errors", seed_errors),
        ("Test blocks", seed_test_blocks),
    ):
        report(f"Preparing Seed: {name}")
        populate(showcase)

    report("Preparing the 16 empty showcase projects")
    for index in range(1, 17):
        showcase.project(f"Empty {index:02}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--serve", action="store_true", help="start the dev UI after seeding"
    )
    parser.add_argument(
        "--api-port", type=int, help="API port when serving the showcase"
    )
    parser.add_argument(
        "--web-port", type=int, help="frontend port when serving the showcase"
    )
    args = parser.parse_args()
    server_ports = {"--api-port": args.api_port, "--web-port": args.web_port}
    for option, port in server_ports.items():
        if port is None:
            continue
        if not args.serve:
            parser.error(f"{option} requires --serve")
        if not 1 <= port <= 65535:
            parser.error(f"{option} must be between 1 and 65535")
    if args.api_port is not None and args.api_port == args.web_port:
        parser.error("the API and frontend need different ports")
    home = configure_showcase()

    with showcase_session(home):
        # These modules capture database settings on import.
        from operad_studio.api.main import create_app
        from operad_studio.migrations.runner import migrate

        migrate()
        with TestClient(create_app()) as client:
            seed(client, report=partial(print, flush=True))
        print(f"Showcase home: {home}", flush=True)
        if args.serve:
            launcher = Path(__file__).with_name("dev.py")
            command = [sys.executable, str(launcher), "dev"]
            for option, port in server_ports.items():
                if port is not None:
                    command.extend([option, str(port)])
            raise SystemExit(subprocess.call(command))


if __name__ == "__main__":
    main()
