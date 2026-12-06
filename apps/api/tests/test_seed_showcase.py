import os
import time
from pathlib import Path
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from scripts import seed_showcase
from scripts.seed_showcase import Showcase, seed

from operad_studio.api.schemas import RuntimeSettings
from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths, sqlite_url


def test_showcase_ignores_existing_home_and_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_home = tmp_path / "user"
    user_home.mkdir()
    user_db = user_home / "app.db"
    user_db.write_bytes(b"existing database")
    checkout = tmp_path / "checkout"
    monkeypatch.setattr(seed_showcase, "find_repo_root", lambda: checkout)
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(user_home))
    monkeypatch.setenv("OPERAD_STUDIO_DATA_DIR", str(user_home))
    monkeypatch.setenv("OPERAD_STUDIO_OUTPUTS_DIR", str(user_home))
    monkeypatch.setenv("DATABASE_URL", sqlite_url(user_db))

    home = seed_showcase.configure_showcase()
    assert home == checkout / ".operad-dev" / "showcase"
    paths = get_paths().ensure()
    assert paths.home == home
    assert paths.data == home / "data"
    assert paths.outputs == home / "outputs"
    assert os.environ["DATABASE_URL"] == sqlite_url(paths.db_file)
    assert list(user_home.iterdir()) == [user_db]
    assert user_db.read_bytes() == b"existing database"


@pytest.fixture(scope="module")
def migrated_showcase_schema() -> None:
    migrate()


def assert_timer_can_queue_and_cancel(showcase: Showcase, pipeline_id: str) -> None:
    def start() -> str:
        return showcase.api("POST", "/runs", {"pipeline_id": pipeline_id})["run_id"]

    running = start()
    run_ids = [running]
    try:
        deadline = time.monotonic() + 45
        while True:
            detail = showcase.api("GET", f"/runs/{running}")
            if any(
                item["block"] == "timer" and item["status"] == "running"
                for item in detail["blocks"]
            ):
                break
            assert detail["status"] in {"pending", "running"}, detail
            assert time.monotonic() < deadline, detail
            time.sleep(0.1)

        queued = start()
        run_ids.append(queued)
        assert showcase.api("GET", f"/runs/{queued}")["status"] == "pending"
        for run_id in (queued, running):
            showcase.api("POST", f"/runs/{run_id}/cancel")
            assert showcase.api("GET", f"/runs/{run_id}")["status"] == "cancelled"
    finally:
        for run_id in run_ids:
            if showcase.api("GET", f"/runs/{run_id}")["status"] in {"pending", "running"}:
                showcase.api("POST", f"/runs/{run_id}/cancel")


@pytest.mark.usefixtures("migrated_showcase_schema")
def test_showcase_contents_and_reruns(client: TestClient) -> None:
    showcase = Showcase(client)

    def projects():
        return {
            project["name"]: project["id"]
            for project in showcase.api("GET", "/projects")
            if project["name"].startswith("Seed: ")
        }

    try:
        seed(client)
        seeded = projects()
        empty_names = {f"Seed: Empty {index:02}" for index in range(1, 17)}
        working_names = {"Seed: Energy analysis", "Seed: Delivery time"}
        assert set(seeded) == empty_names | working_names | {
            "Seed: Pipeline errors",
            "Seed: Test blocks",
        }

        def snapshot():
            contents = {}
            for name, project_id in seeded.items():
                project_path = f"/projects/{project_id}"
                pipelines = showcase.api("GET", f"{project_path}/pipelines")
                files = showcase.api("GET", f"{project_path}/data-files")
                contents[name] = (
                    files,
                    {
                        pipeline["name"]: (
                            showcase.api("GET", f"/pipelines/{pipeline['id']}"),
                            showcase.api("GET", f"/runs?pipeline_id={pipeline['id']}"),
                        )
                        for pipeline in pipelines
                    },
                )
            return contents

        before = snapshot()
        for name, (files, pipelines) in before.items():
            if name in empty_names:
                assert not files and not pipelines
                continue
            assert len(pipelines) >= 3
            for title, (detail, runs) in pipelines.items():
                definition = detail["definition"]
                report = showcase.api("POST", "/pipelines/validate", definition)
                draft_issue = {
                    "Missing connection": "missing_required_input",
                    "Chart connected to a dataset input": "incompatible_types",
                }.get(title)
                if draft_issue:
                    assert report["valid"] is False
                    assert draft_issue in {issue["code"] for issue in report["issues"]}
                    assert not runs
                elif title.endswith("pass-through timer"):
                    assert report["valid"] is True
                    assert not runs
                else:
                    assert report["valid"] is True
                    expected = "failed" if name == "Seed: Pipeline errors" else "succeeded"
                    assert [run["status"] for run in runs] == [expected]

        errors = before["Seed: Pipeline errors"][1]
        for pipeline_name, block_id, missing_column in (
            ("Unknown training target", "train", "missing_target"),
            ("Unknown chart column", "chart", "missing_column"),
        ):
            run_id = errors[pipeline_name][1][0]["id"]
            detail = showcase.api("GET", f"/runs/{run_id}")
            assert [
                (block["block"], block["error"])
                for block in detail["blocks"]
                if block["status"] == "failed"
            ] == [(block_id, f"ValueError: missing columns: {missing_column}")]

        overview = before["Seed: Energy analysis"][1]["Energy overview"][1][0]
        assert any(
            artifact["kind"] == "plot"
            for artifact in showcase.api("GET", f"/runs/{overview['id']}/artifacts")
        )

        export = get_paths().outputs / "delivery-predictions.csv"
        assert export.read_text(encoding="utf-8").splitlines()[0] == (
            "distance,stops,minutes,prediction"
        )

        delivery = before["Seed: Delivery time"][1]
        train = delivery["Train and evaluate a delivery model"][1][0]
        artifacts = showcase.api("GET", f"/runs/{train['id']}/artifacts")
        models = {artifact["id"] for artifact in artifacts if artifact["kind"] == "sklearn.model"}
        prediction = delivery["Predict with the saved delivery model"][0]["definition"]
        assert (
            next(b for b in prediction["blocks"] if b["block"] == "artifact.load")["config"][
                "artifact_id"
            ]
            in models
        )
        repeatable, runs = before["Seed: Test blocks"][1]["Collect numbers with a prefix"]
        collected = showcase.api("GET", f"/runs/{runs[0]['id']}")
        collector = next(block for block in collected["blocks"] if block["block"] == "collect")
        assert collector["outputs"]["numbers"] == [99, 12, 34]
        assert [
            (edge["target"]["port"], edge["target"].get("slot"))
            for edge in repeatable["definition"]["links"]
        ] == [("values", "first"), ("values", "second"), ("prefix", None)]

        seed(client)
        assert projects() == seeded
        assert snapshot() == before
    finally:
        for project_id in projects().values():
            client.delete(f"/api/projects/{project_id}").raise_for_status()


@pytest.fixture
def single_worker_showcase(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "operad_studio.api.main.SettingsStore.load",
        lambda _store: RuntimeSettings(max_run_workers=1),
    )


@pytest.mark.usefixtures("migrated_showcase_schema", "single_worker_showcase")
def test_seeded_timer_queues_and_cancels(client: TestClient) -> None:
    showcase = Showcase(client)
    project = showcase.project("Test blocks")
    try:
        seed_showcase.seed_test_blocks(showcase)
        pipelines = showcase.api("GET", f"/projects/{project}/pipelines")
        timer = next(p for p in pipelines if p["name"] == "30-second pass-through timer")
        assert_timer_can_queue_and_cancel(showcase, timer["id"])
    finally:
        client.delete(f"/api/projects/{project}").raise_for_status()


def test_showcase_lock_is_released_after_failure(tmp_path: Path) -> None:
    home = tmp_path / "showcase"
    with pytest.raises(RuntimeError, match="interrupted"), seed_showcase.showcase_session(home):
        with (
            pytest.raises(SystemExit, match="already in use"),
            seed_showcase.showcase_session(home),
        ):
            pytest.fail("A second session acquired the same home")
        raise RuntimeError("interrupted")

    with seed_showcase.showcase_session(home):
        assert (home / ".showcase-lock.sqlite").is_file()


def test_reusing_a_run_skips_other_definitions_and_missing_snapshots() -> None:
    current = {"name": "Current"}
    responses = {
        "/api/pipelines/p1": (200, {"definition": current}),
        "/api/runs": (
            200,
            [
                {"id": "missing", "status": "succeeded"},
                {"id": "old", "status": "succeeded"},
                {"id": "current", "status": "succeeded"},
            ],
        ),
        "/api/runs/missing/snapshot": (404, {}),
        "/api/runs/old/snapshot": (200, {"definition": {"name": "Old"}}),
        "/api/runs/current/snapshot": (200, {"definition": current}),
    }

    def reply(request: httpx.Request) -> httpx.Response:
        status, body = responses[request.url.path]
        return httpx.Response(status, json=body)

    # The real transport supplies status handling and records the request URL.
    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(reply)) as transport:
        client = Mock(spec=TestClient, wraps=transport)
        assert Showcase(client).previous_run("p1", "succeeded") == "current"


@pytest.mark.usefixtures("migrated_showcase_schema")
def test_reusing_a_fixture_rejects_different_content(client: TestClient) -> None:
    showcase = Showcase(client)
    name = "same-name.csv"
    project = showcase.project("Fixture integrity")
    try:
        original = showcase.file(project, name, "value\n1\n")
        with pytest.raises(RuntimeError, match="no longer matches"):
            showcase.file(project, name, "value\n2\n")
        assert showcase.file(project, name, "value\n1\n") == original
        assert client.get(f"/api/data-files/{original}/content").content == b"value\n1\n"
    finally:
        client.delete(f"/api/projects/{project}").raise_for_status()


def test_delivery_reuse_requires_the_saved_model_artifact() -> None:
    definition = {"name": "Delivery training"}
    response_by_path = {
        "/api/pipelines/train": {"definition": definition},
        "/api/runs": [
            {"id": "missing-model", "status": "succeeded"},
            {"id": "with-model", "status": "succeeded"},
        ],
        "/api/runs/missing-model/snapshot": {"definition": definition},
        "/api/runs/with-model/snapshot": {"definition": definition},
        "/api/runs/missing-model/artifacts": [{"id": "metrics", "kind": "metrics"}],
        "/api/runs/with-model/artifacts": [{"id": "regressor", "kind": "sklearn.model"}],
    }

    def reply(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=response_by_path[request.url.path])

    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(reply)) as transport:
        showcase = Showcase(Mock(spec=TestClient, wraps=transport))
        assert showcase.previous_run("train", "succeeded", artifact_kind="sklearn.model") == (
            "with-model"
        )
        response_by_path["/api/runs/with-model/artifacts"] = []
        assert showcase.previous_run("train", "succeeded", artifact_kind="sklearn.model") is None


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--api-port", "9000"], "requires --serve"),
        (["--serve", "--web-port", "70000"], "must be between 1 and 65535"),
        (["--serve", "--api-port", "9000", "--web-port", "9000"], "different ports"),
    ],
)
def test_showcase_rejects_invalid_server_arguments(
    args: list[str], message: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    configure = Mock()
    monkeypatch.setattr(seed_showcase, "configure_showcase", configure)
    monkeypatch.setattr("sys.argv", ["seed_showcase.py", *args])
    with pytest.raises(SystemExit) as exit_info:
        seed_showcase.main()
    assert exit_info.value.code == 2
    assert message in capsys.readouterr().err
    configure.assert_not_called()


def test_showcase_passes_ports_to_dev_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "sys.argv",
        [
            "seed_showcase.py",
            "--serve",
            "--api-port",
            "8001",
            "--web-port",
            "5174",
        ],
    )
    monkeypatch.setattr(seed_showcase, "configure_showcase", lambda: tmp_path)
    monkeypatch.setattr(seed_showcase, "TestClient", MagicMock())
    monkeypatch.setattr("operad_studio.api.main.create_app", Mock())
    monkeypatch.setattr("operad_studio.migrations.runner.migrate", Mock())
    populate = Mock()
    monkeypatch.setattr(seed_showcase, "seed", populate)

    def launch(command: list[str]) -> int:
        assert Path(command[1]).name == "dev.py"
        assert command[2:] == ["dev", "--api-port", "8001", "--web-port", "5174"]
        populate.assert_called_once()
        with (
            pytest.raises(SystemExit, match="already in use"),
            seed_showcase.showcase_session(tmp_path),
        ):
            pytest.fail("The home should stay locked while serving")
        return 0

    monkeypatch.setattr(seed_showcase.subprocess, "call", launch)
    with pytest.raises(SystemExit) as exit_info:
        seed_showcase.main()
    assert exit_info.value.code == 0
