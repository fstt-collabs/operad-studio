"""Tests for the real data-file, transform, training, and export blocks."""

from __future__ import annotations

import base64
import json
import pickle
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.linear_model import LinearRegression
from sqlalchemy import delete, select

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.main import app
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    DataFile,
    Pipeline,
    PipelineRun,
    Project,
    RunEventRecord,
)
from operad_studio.api.project_store import ProjectStore
from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ARTIFACT,
    DATASET,
    MODEL,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Dataset,
    Model,
    Port,
    as_artifact,
    as_dataset,
    builtin_registry,
    builtin_runner_registry,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.blocks.real import (
    EXPORT,
    LOAD_CSV,
    REAL_BLOCKS,
    SCALE,
    TRAIN,
    run_export,
    run_export_dataset,
    run_load_csv,
    run_load_excel,
    run_load_json,
    run_scale,
    run_train,
)
from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths
from operad_studio.pipelines import PipelineExecutor, PipelineManager, RunStatus
from operad_studio.runs.recorder import RunRecorder

_CSV = b"x,y\n1,2\n2,4\n3,6\n4,8\n5,10\n6,12\n"


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_rows() -> Iterator[None]:
    models = (
        RunEventRecord,
        ArtifactMetadataRecord,
        BlockRun,
        PipelineRun,
        Pipeline,
        DataFile,
        Project,
    )
    with SessionLocal() as session:
        for model in models:
            session.execute(delete(model))
        session.commit()
    yield
    with SessionLocal() as session:
        for model in models:
            session.execute(delete(model))
        session.commit()


def test_real_block_definitions() -> None:
    assert [block.id for block in REAL_BLOCKS] == [
        "data.load_csv",
        "data.load_json",
        "data.load_excel",
        "features.scale",
        "model.train",
        "export.file",
        "export.dataset",
    ]
    assert LOAD_CSV.outputs == (Port(name="data", data_type=DATASET),)
    assert SCALE.inputs == (Port(name="data", data_type=DATASET),)
    assert SCALE.outputs == (Port(name="data", data_type=DATASET),)
    assert TRAIN.inputs == (Port(name="data", data_type=DATASET),)
    assert TRAIN.outputs == (
        Port(name="model", data_type=MODEL),
        Port(name="model_file", data_type=ARTIFACT),
    )
    assert EXPORT.inputs == (Port(name="artifact", data_type=ARTIFACT),)
    assert EXPORT.outputs == ()
    assert set(SCALE.config_schema["properties"]) == {"columns"}
    assert set(TRAIN.config_schema["properties"]) == {"target"}
    for block in REAL_BLOCKS:
        assert block.name and block.version and block.description


def test_real_runners_opt_into_context_and_logging() -> None:
    registry = builtin_runner_registry()
    for block_id in ("data.load_csv", "model.train", "export.file"):
        assert registry.accepts_context(block_id)
        assert registry.accepts_log(block_id)
    assert not registry.accepts_context("features.scale")
    assert registry.accepts_log("features.scale")


def test_read_artifact_requires_an_artifact_store() -> None:
    context = BlockContext(run_id="run-1")
    with pytest.raises(RuntimeError, match="no artifact store"):
        context.read_artifact(ArtifactRef(id="a" * 32))


def test_payloads_reject_loose_values_and_summarize_themselves() -> None:
    dataset = Dataset(pd.DataFrame({"a": [1, 2], "b": [3, 4]}))
    ref = ArtifactRef(id="a" * 32)
    model = Model(object(), artifact=ref)

    assert as_dataset(dataset) is dataset
    assert as_artifact(ref) is ref
    assert dataset.as_record() == {"kind": "dataset", "rows": 2, "columns": ["a", "b"]}
    assert model.as_record() == {
        "kind": "model",
        "estimator": "object",
        "artifact": {"id": ref.id},
    }
    with pytest.raises(TypeError, match="expected a Dataset"):
        as_dataset({"path": "in.csv"})
    with pytest.raises(TypeError, match="expected an ArtifactRef"):
        as_artifact("not a reference")


def test_load_csv_reads_a_project_file(tmp_path: Any) -> None:
    project_id = ProjectStore().create("Source").id
    data_files = DataFileStore(root=tmp_path / "files")
    saved = data_files.save(project_id, "data.csv", _CSV)
    context = BlockContext(
        run_id="run-1",
        project_id=project_id,
        data_files=data_files,
        artifacts=ArtifactStore(tmp_path / "artifacts"),
    )
    logs: list[str] = []

    produced = run_load_csv(
        config={"file_id": saved.id}, inputs={}, context=context, log=logs.append
    )

    assert as_dataset(produced["data"]).frame.to_dict("list") == {
        "x": [1, 2, 3, 4, 5, 6],
        "y": [2, 4, 6, 8, 10, 12],
    }
    assert logs == [f"loaded 6 rows from {saved.id}"]


def test_load_csv_preserves_selected_text_columns(tmp_path: Path) -> None:
    project_id = ProjectStore().create("Text CSV").id
    data_files = DataFileStore(root=tmp_path)
    saved = data_files.save(project_id, "text.csv", b'code,text,score\n00123,"NA",10\n00456,"",\n')
    context = BlockContext(run_id="text-csv", project_id=project_id, data_files=data_files)

    result = run_load_csv(
        config={"file_id": saved.id, "text_columns": ["text", "code"]},
        inputs={},
        context=context,
        log=lambda _: None,
    )

    frame = as_dataset(result["data"]).frame
    assert frame["code"].tolist() == ["00123", "00456"]
    assert frame["text"].tolist() == ["NA", ""]
    assert frame["score"].dropna().tolist() == [10.0]
    assert frame["score"].isna().tolist() == [False, True]


def test_load_csv_rejects_another_projects_file(tmp_path: Any) -> None:
    project_id = ProjectStore().create("Source").id
    other_id = ProjectStore().create("Other").id
    data_files = DataFileStore(root=tmp_path / "files")
    foreign = data_files.save(other_id, "foreign.csv", _CSV)
    context = BlockContext(run_id="run-1", project_id=project_id, data_files=data_files)
    logs: list[str] = []

    with pytest.raises(FileNotFoundError, match="unknown data file"):
        run_load_csv(config={"file_id": foreign.id}, inputs={}, context=context, log=logs.append)


def test_missing_csv_passes_config_validation_and_fails_during_execution(tmp_path: Path) -> None:
    definition = {
        "name": "Missing CSV",
        "blocks": [{"id": "load", "block": "data.load_csv", "config": {"file_id": "missing-file"}}],
        "links": [],
    }
    manager = PipelineManager(builtin_registry())
    report = manager.validate(definition)
    assert report.valid
    assert not report.issues

    project_id = ProjectStore().create("Source").id
    context = BlockContext(
        run_id="missing-csv",
        project_id=project_id,
        data_files=DataFileStore(root=tmp_path / "files"),
    )
    executor = PipelineExecutor(builtin_runner_registry())
    try:
        run = executor.run(manager.parse(definition), context=context)
    finally:
        executor.close()

    assert run.status is RunStatus.FAILED
    (result,) = run.results
    assert result.block == "load"
    assert result.status is RunStatus.FAILED
    assert result.error is not None
    assert "unknown data file 'missing-file'" in result.error


@pytest.mark.parametrize("lines", [False, True], ids=["records", "jsonl"])
def test_json_round_trip_preserves_strings(tmp_path: Path, lines: bool) -> None:
    project_id = ProjectStore().create("Source").id
    data_files = DataFileStore(root=tmp_path)
    context = BlockContext(run_id="run-1", project_id=project_id, data_files=data_files)
    records = [
        {"00123": "0000123", "date": "2026-11-24", "count": 2},
        {"00123": "0000042", "date": "2026-11-25", "count": 3},
    ]
    if lines:
        name = "source.jsonl"
        content = "\n".join(json.dumps(record) for record in records)
    else:
        name = "source.json"
        content = json.dumps(records)
    saved = data_files.save(project_id, name, content.encode())
    logs: list[str] = []

    loaded = run_load_json(
        config={"file_id": saved.id, "lines": lines}, inputs={}, context=context, log=logs.append
    )
    assert as_dataset(loaded["data"]).frame.to_dict("records") == records

    run_export_dataset(
        config={"name": "exported.json", "location": "project"},
        inputs=loaded,
        context=context,
        log=logs.append,
    )
    (exported,) = [file for file in data_files.list(project_id) if file.name == "exported.json"]
    assert json.loads(data_files.read(exported.id)) == records


def test_excel_round_trip_preserves_formula_like_text(tmp_path: Path) -> None:
    project_id = ProjectStore().create("Source").id
    data_files = DataFileStore(root=tmp_path)
    context = BlockContext(run_id="run-1", project_id=project_id, data_files=data_files)
    frame = pd.DataFrame({"=label": ["=1+1", "literal"], "value": [2, 4]})
    logs: list[str] = []

    run_export_dataset(
        config={"name": "exported.xlsx", "location": "project"},
        inputs={"data": Dataset(frame)},
        context=context,
        log=logs.append,
    )
    (exported,) = data_files.list(project_id)
    loaded = run_load_excel(
        config={"file_id": exported.id, "sheet_name": "Sheet1"},
        inputs={},
        context=context,
        log=logs.append,
    )

    assert as_dataset(loaded["data"]).frame.to_dict("records") == frame.to_dict("records")


def test_scale_defaults_to_numeric_columns() -> None:
    source = Dataset(pd.DataFrame({"x": [1.0, 2.0, 3.0], "label": ["a", "b", "c"]}))
    logs: list[str] = []

    scaled = as_dataset(run_scale(config={}, inputs={"data": source}, log=logs.append)["data"])

    assert scaled.frame["x"].tolist() == pytest.approx([-1.224744871, 0.0, 1.224744871])
    assert scaled.frame["label"].tolist() == ["a", "b", "c"]
    assert logs == ["scaled 1 column(s)"]


def test_scale_copies_the_frame_and_scales_the_chosen_columns() -> None:
    source = Dataset(pd.DataFrame({"x": [1.0, 2.0, 3.0], "label": ["a", "b", "c"]}))
    logs: list[str] = []

    produced = run_scale(config={"columns": ["x"]}, inputs={"data": source}, log=logs.append)

    scaled = as_dataset(produced["data"])
    assert scaled is not source
    assert scaled.frame["x"].tolist() == pytest.approx([-1.224744871, 0.0, 1.224744871])
    assert scaled.frame["label"].tolist() == ["a", "b", "c"]
    assert source.frame["x"].tolist() == [1.0, 2.0, 3.0]
    assert logs == ["scaled 1 column(s)"]
    with pytest.raises(TypeError, match="expected a Dataset"):
        run_scale(config={}, inputs={"data": {"path": "in.csv"}}, log=logs.append)
    with pytest.raises(ValueError, match="missing columns: nope"):
        run_scale(config={"columns": ["nope"]}, inputs={"data": source}, log=logs.append)


def test_train_fits_a_model_and_emits_the_fitted_artifact(tmp_path: Any) -> None:
    store = ArtifactStore(tmp_path)
    context = BlockContext(run_id="run-1", block_id="fit", artifacts=store)
    frame = Dataset(
        pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], "y": [2.0, 4.0, 6.0, 8.0, 10.0, 12.0]})
    )
    logs: list[str] = []

    produced = run_train(
        config={"target": "y"}, inputs={"data": frame}, context=context, log=logs.append
    )

    model = produced["model"]
    ref = as_artifact(produced["model_file"])
    assert isinstance(model, Model) and model.artifact == ref
    assert model.as_record()["estimator"] == "LinearRegression"
    metadata = store.get_metadata(ref)
    assert (metadata.kind, metadata.block, metadata.run) == ("sklearn.model", "fit", "run-1")
    assert pickle.loads(store.read(ref)).predict(pd.DataFrame({"x": [8.0]}))[0] == pytest.approx(
        16.0
    )
    assert logs[0].startswith("fitted LinearRegression as ")
    with pytest.raises(ValueError, match="missing columns: nope"):
        run_train(
            config={"target": "nope"}, inputs={"data": frame}, context=context, log=logs.append
        )


def test_export_writes_the_artifact_to_the_outputs_directory(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_OUTPUTS_DIR", str(tmp_path / "outputs"))
    store = ArtifactStore(tmp_path / "artifacts")
    ref = store.write(b"model bytes", kind="sklearn.model", block="fit", run="run-1")
    context = BlockContext(run_id="run-1", block_id="save", artifacts=store)
    logs: list[str] = []

    assert (
        run_export(
            config={"name": "model.pkl"}, inputs={"artifact": ref}, context=context, log=logs.append
        )
        == {}
    )
    assert (tmp_path / "outputs" / "model.pkl").read_bytes() == b"model bytes"
    assert logs[0].startswith(f"exported {ref.id} to ")
    with pytest.raises(ValueError, match="plain file name"):
        run_export(
            config={"name": "../escape.pkl"},
            inputs={"artifact": ref},
            context=context,
            log=logs.append,
        )
    with pytest.raises(TypeError, match="expected an ArtifactRef"):
        run_export(
            config={"name": "model.pkl"},
            inputs={"artifact": "not a reference"},
            context=context,
            log=logs.append,
        )


def test_executor_passes_the_live_dataset_and_records_a_summary() -> None:
    def load(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"data": Dataset(pd.DataFrame({"a": [1, 2]}))}

    received: list[Dataset] = []

    def check(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
        received.append(inputs["data"])
        return {}

    definitions = (
        BlockDefinition(
            id="producer",
            name="Producer",
            version="1.0.0",
            outputs=(Port(name="data", data_type=DATASET),),
        ),
        BlockDefinition(
            id="consumer",
            name="Consumer",
            version="1.0.0",
            inputs=(Port(name="data", data_type=DATASET),),
        ),
    )
    registry = BlockRegistry()
    runners = BlockRunnerRegistry()
    for definition in definitions:
        registry.register(definition)
    runners.register("producer", load)
    runners.register("consumer", check)
    pipeline = PipelineManager(registry).parse(
        {
            "name": "payloads",
            "blocks": [
                {"id": "load", "block": "producer"},
                {"id": "verify", "block": "consumer"},
            ],
            "links": [
                {
                    "source": {"block": "load", "port": "data"},
                    "target": {"block": "verify", "port": "data"},
                }
            ],
        }
    )
    recorder = RunRecorder()

    result = PipelineExecutor(runners).run(pipeline, recorder=recorder)

    assert result.status is RunStatus.SUCCEEDED
    live = result.results[0].outputs["data"]
    assert isinstance(live, Dataset)
    assert received == [live]
    assert recorder.record.block("load").outputs["data"] == {
        "kind": "dataset",
        "rows": 2,
        "columns": ["a"],
    }


def _run_stored_pipeline(client: TestClient, pipeline_id: str) -> dict[str, Any]:
    started = client.post("/api/runs", json={"pipeline_id": pipeline_id})
    assert started.status_code == 202
    run_id = started.json()["run_id"]

    # Windows workers import the full ML stack before reporting any progress.
    deadline = time.monotonic() + 120
    while True:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        detail = response.json()
        assert detail["status"] not in {"failed", "cancelled"}, detail["blocks"]
        # A successful run can be visible before the watcher removes its PID file.
        if detail["status"] == "succeeded" and run_id not in app.state.supervisor._active:
            return detail
        if time.monotonic() >= deadline:
            pytest.fail(f"run {run_id} did not finish before the deadline: {detail['blocks']}")
        time.sleep(0.05)


def test_real_pipeline_runs_through_the_http_api(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "demo"}).json()
    uploaded = client.post(
        f"/api/projects/{project['id']}/data-files",
        json={"name": "data.csv", "content": base64.b64encode(_CSV).decode()},
    )
    assert uploaded.status_code == 201
    file_id = uploaded.json()["id"]
    definition = {
        "name": "train and export",
        "blocks": [
            {"id": "load", "block": "data.load_csv", "config": {"file_id": file_id}},
            {"id": "scale", "block": "features.scale", "config": {"columns": ["x"]}},
            {"id": "fit", "block": "model.train", "config": {"target": "y"}},
            {"id": "save", "block": "export.file", "config": {"name": "exported-model.pkl"}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "scale", "port": "data"},
            },
            {
                "source": {"block": "scale", "port": "data"},
                "target": {"block": "fit", "port": "data"},
            },
            {
                "source": {"block": "fit", "port": "model_file"},
                "target": {"block": "save", "port": "artifact"},
            },
        ],
    }
    stored = client.post(
        f"/api/projects/{project['id']}/pipelines",
        json={"name": "stored", "definition": definition},
    )
    assert stored.status_code == 201
    detail = _run_stored_pipeline(client, stored.json()["id"])
    run_id = detail["id"]
    snapshot = client.get(f"/api/runs/{run_id}/snapshot")
    assert snapshot.status_code == 200
    assert snapshot.json()["inputs"] == [
        {"id": file_id, "kind": "data_file", "checksum": uploaded.json()["checksum"]}
    ]
    outputs = {block["block"]: block["outputs"] for block in detail["blocks"]}
    assert outputs["load"]["data"] == {"kind": "dataset", "rows": 6, "columns": ["x", "y"]}
    assert outputs["fit"]["model"]["kind"] == "model"
    artifact_id = outputs["fit"]["model_file"]["id"]

    with SessionLocal() as session:
        row = session.scalar(
            select(ArtifactMetadataRecord).where(ArtifactMetadataRecord.id == artifact_id)
        )
        kinds = list(session.scalars(select(ArtifactMetadataRecord.kind)).all())
    assert row is not None and row.run_id == run_id
    assert not any(kind.startswith("handoff") for kind in kinds)
    artifact_bytes = app.state.artifact_store.read(artifact_id)
    estimator = pickle.loads(artifact_bytes)
    assert isinstance(estimator, LinearRegression)
    # The transform standardized x before fitting, so the intercept absorbs the
    # original mean: at standardized x = 0 the model predicts y = 2 * 3.5 = 7.
    assert estimator.predict(pd.DataFrame({"x": [0.0]}))[0] == pytest.approx(7.0)
    assert (get_paths().outputs / "exported-model.pkl").read_bytes() == artifact_bytes


def test_parallel_diagnostic_blocks_persist_and_export_plots(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "diagnostic plots"}).json()
    project_path = f"/api/projects/{project['id']}"
    upload = client.post(
        f"{project_path}/data-files",
        json={"name": "data.csv", "content": base64.b64encode(_CSV).decode()},
    )
    assert upload.status_code == 201
    definition = {
        "name": "regression diagnostics",
        "blocks": [
            {"id": "load", "block": "data.load_csv", "config": {"file_id": upload.json()["id"]}},
            {"id": "fit", "block": "model.linear_regression", "config": {"target": "y"}},
            {"id": "residuals", "block": "viz.residual_plot", "config": {"target": "y"}},
            {"id": "importance", "block": "viz.feature_importance"},
            {"id": "export", "block": "export.file", "config": {"name": "residuals.png"}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "fit", "port": "data"},
            },
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "residuals", "port": "data"},
            },
            {
                "source": {"block": "fit", "port": "model"},
                "target": {"block": "residuals", "port": "model"},
            },
            {
                "source": {"block": "fit", "port": "model"},
                "target": {"block": "importance", "port": "model"},
            },
            {
                "source": {"block": "residuals", "port": "plot"},
                "target": {"block": "export", "port": "artifact"},
            },
        ],
    }
    stored = client.post(
        f"{project_path}/pipelines", json={"name": definition["name"], "definition": definition}
    )
    assert stored.status_code == 201
    run = _run_stored_pipeline(client, stored.json()["id"])
    outputs = {block["block"]: block["outputs"] for block in run["blocks"]}

    with SessionLocal() as session:
        plots = session.scalars(
            select(ArtifactMetadataRecord).where(
                ArtifactMetadataRecord.run_id == run["id"], ArtifactMetadataRecord.kind == "plot"
            )
        ).all()
    assert {row.id for row in plots} == {
        outputs["residuals"]["plot"]["id"],
        outputs["importance"]["plot"]["id"],
    }
    for row in plots:
        assert app.state.artifact_store.read(row.id).startswith(b"\x89PNG\r\n\x1a\n")
    assert (get_paths().outputs / "residuals.png").read_bytes() == app.state.artifact_store.read(
        outputs["residuals"]["plot"]["id"]
    )


def test_project_exports_keep_distinct_files_on_rerun(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "demo"})
    assert project.status_code == 201
    project_path = f"/api/projects/{project.json()['id']}"
    records = [{"x": 1, "y": 2}, {"x": 2, "y": 4}]
    original = json.dumps(records).encode()
    uploaded = client.post(
        f"{project_path}/data-files",
        json={"name": "data.json", "content": base64.b64encode(original).decode()},
    )
    assert uploaded.status_code == 201
    definition = {
        "name": "train and save to project",
        "blocks": [
            {"id": "load", "block": "data.load_json", "config": {"file_id": uploaded.json()["id"]}},
            {"id": "fit", "block": "model.train", "config": {"target": "y"}},
            {
                "id": "save_model",
                "block": "export.file",
                "config": {"name": "model.pkl", "location": "project"},
            },
            {
                "id": "save_data",
                "block": "export.dataset",
                "config": {"name": "data.json", "location": "project"},
            },
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "fit", "port": "data"},
            },
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "save_data", "port": "data"},
            },
            {
                "source": {"block": "fit", "port": "model_file"},
                "target": {"block": "save_model", "port": "artifact"},
            },
        ],
    }
    stored = client.post(
        f"{project_path}/pipelines", json={"name": "stored", "definition": definition}
    )
    assert stored.status_code == 201
    pipeline_id = stored.json()["id"]

    model_exports = {}
    for name in ("model.pkl", "model (2).pkl"):
        detail = _run_stored_pipeline(client, pipeline_id)
        fit = next(block for block in detail["blocks"] if block["block"] == "fit")
        model_exports[name] = app.state.artifact_store.read(fit["outputs"]["model_file"]["id"])

    listing = client.get(f"{project_path}/data-files")
    assert listing.status_code == 200
    ids_by_name = {file["name"]: file["id"] for file in listing.json()}
    assert ids_by_name["data.json"] == uploaded.json()["id"]
    assert set(ids_by_name) == {"data.json", "data (2).json", "data (3).json", *model_exports}

    contents_by_name = {}
    for name, file_id in ids_by_name.items():
        response = client.get(f"/api/data-files/{file_id}/content")
        assert response.status_code == 200
        contents_by_name[name] = response.content
    assert contents_by_name["data.json"] == original
    for name in ("data (2).json", "data (3).json"):
        assert json.loads(contents_by_name[name]) == records
    for name, expected in model_exports.items():
        assert contents_by_name[name] == expected


def test_default_dataset_export_is_a_named_run_artifact(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "demo"}).json()
    path = f"/api/projects/{project['id']}"
    uploaded = client.post(
        f"{path}/data-files",
        json={"name": "input.csv", "content": base64.b64encode(b"x,y\n1,2\n").decode()},
    ).json()
    filename = 'résumé "1".csv'
    definition = {
        "name": "export table",
        "blocks": [
            {"id": "load", "block": "data.load_csv", "config": {"file_id": uploaded["id"]}},
            {"id": "export", "block": "export.dataset", "config": {"name": filename}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "export", "port": "data"},
            },
        ],
    }
    pipeline = client.post(f"{path}/pipelines", json={"name": "stored", "definition": definition})
    assert pipeline.status_code == 201
    run = _run_stored_pipeline(client, pipeline.json()["id"])
    (artifact,) = client.get(f"/api/runs/{run['id']}/artifacts").json()
    assert artifact["filename"] == filename
    assert artifact["kind"] == "dataset.export"
    assert client.get(f"{path}/context").json()["artifacts"] == [artifact]
    assert [file["id"] for file in client.get(f"{path}/data-files").json()] == [uploaded["id"]]
    assert not (get_paths().outputs / filename).exists()
    content = f"/api/artifacts/{artifact['id']}/content"
    response = client.get(content)
    assert response.content == b"x,y\n1,2\n"
    assert (
        "filename*=UTF-8''r%C3%A9sum%C3%A9%20%221%22.csv" in response.headers["content-disposition"]
    )
    assert client.get(f"{content}?table=csv").json()["rows"][0]["values"] == ["1", "2"]
