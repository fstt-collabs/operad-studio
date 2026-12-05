import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from operad_studio.api.db import Base, SessionLocal, engine
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    PipelineRun,
    Project,
    RunEventRecord,
)
from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths
from operad_studio.pipelines.models import RunStatus

_RUN_ID = "a" * 32
_ARTIFACT_ID = "b" * 32
_CHECKSUM = "c" * 64


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_schema() -> Iterator[None]:
    yield
    with SessionLocal() as session:
        session.query(ArtifactMetadataRecord).delete()
        session.query(RunEventRecord).delete()
        session.query(BlockRun).delete()
        session.query(PipelineRun).delete()
        session.query(Project).delete()
        session.commit()


def _event_payload(run_id: str, at: datetime, kind: str, **fields: object) -> dict[str, object]:
    return {"run_id": run_id, "at": at.isoformat(), "kind": kind, **fields}


def _run(*, run_id: str = _RUN_ID) -> PipelineRun:
    at = datetime.now(UTC)
    run = PipelineRun(
        id=run_id,
        pipeline="demo",
        status=RunStatus.SUCCEEDED,
        started_at=at,
        finished_at=at,
    )
    run.blocks.append(
        BlockRun(
            block="load",
            position=0,
            status=RunStatus.SUCCEEDED,
            started_at=at,
            finished_at=at,
            outputs={"data": {"path": "in.csv"}},
        )
    )
    run.blocks.append(BlockRun(block="save", position=1, status=RunStatus.PENDING))
    run.events.append(
        RunEventRecord(at=at, kind="run_started", payload=_event_payload(run_id, at, "run_started"))
    )
    run.events.append(
        RunEventRecord(
            at=at,
            kind="log",
            block="load",
            payload=_event_payload(run_id, at, "log", message="loading"),
        )
    )
    return run


def test_migration_creates_the_run_and_artifact_tables() -> None:
    assert set(inspect(engine).get_table_names()) >= {
        "alembic_version",
        "pipeline_runs",
        "block_runs",
        "run_events",
        "artifact_metadata",
        "run_snapshots",
        "run_inputs",
    }


def test_models_are_registered_on_the_shared_base() -> None:
    assert set(Base.metadata.tables) >= {
        "pipeline_runs",
        "block_runs",
        "run_events",
        "artifact_metadata",
        "run_snapshots",
        "run_inputs",
    }


def test_migration_links_runs_to_projects() -> None:
    columns = {column["name"] for column in inspect(engine).get_columns("pipeline_runs")}
    assert "project_id" in columns
    assert "project_id" in PipelineRun.__table__.columns

    with SessionLocal() as session:
        project = Project(id="p" * 32, name="linked", created_at=datetime.now(UTC))
        session.add(project)
        session.add(
            PipelineRun(
                id="r" * 32, project_id=project.id, pipeline="demo", status=RunStatus.PENDING
            )
        )
        session.commit()
        run_id = "r" * 32

    with SessionLocal() as session:
        session.delete(session.get(Project, "p" * 32))
        session.commit()

    with SessionLocal() as session:
        assert session.get(PipelineRun, run_id) is None


def test_run_blocks_events_and_artifact_metadata_round_trip() -> None:
    with SessionLocal() as session:
        session.add(_run())
        session.add(
            ArtifactMetadataRecord(
                id=_ARTIFACT_ID,
                kind="model",
                size=4,
                checksum=_CHECKSUM,
                block="train",
                run_id=_RUN_ID,
            )
        )
        session.commit()

    with SessionLocal() as session:
        run = session.get(PipelineRun, _RUN_ID)
        assert run is not None
        assert run.pipeline == "demo"
        assert run.status is RunStatus.SUCCEEDED
        assert run.started_at is not None

        assert [(block.block, block.position) for block in run.blocks] == [
            ("load", 0),
            ("save", 1),
        ]
        assert run.blocks[0].status is RunStatus.SUCCEEDED
        assert run.blocks[0].outputs == {"data": {"path": "in.csv"}}
        assert run.blocks[1].outputs == {}

        assert [event.kind for event in run.events] == ["run_started", "log"]
        assert run.events[1].block == "load"
        assert run.events[1].payload["message"] == "loading"

        artifact = session.get(ArtifactMetadataRecord, _ARTIFACT_ID)
        assert artifact is not None
        assert (artifact.kind, artifact.size, artifact.checksum) == ("model", 4, _CHECKSUM)
        assert artifact.block == "train"
        assert artifact.run_id == _RUN_ID

    with sqlite3.connect(get_paths().db_file) as connection:
        stored_status = connection.execute(
            "SELECT status FROM pipeline_runs WHERE id = ?", (_RUN_ID,)
        ).fetchone()
    assert stored_status == ("succeeded",)


def test_deleting_a_run_cascades_to_progress_but_keeps_artifact_metadata() -> None:
    with SessionLocal() as session:
        run = _run()
        session.add(run)
        session.add(
            ArtifactMetadataRecord(
                id=_ARTIFACT_ID,
                kind="model",
                size=4,
                checksum=_CHECKSUM,
                block="train",
                run_id=_RUN_ID,
            )
        )
        session.commit()
        block_id = run.blocks[0].id
        event_id = run.events[0].id

    with SessionLocal() as session:
        session.delete(session.get(PipelineRun, _RUN_ID))
        session.commit()

    with SessionLocal() as session:
        assert session.get(BlockRun, block_id) is None
        assert session.get(RunEventRecord, event_id) is None
        artifact = session.get(ArtifactMetadataRecord, _ARTIFACT_ID)
        assert artifact is not None
        assert artifact.run_id is None


def test_artifact_metadata_can_exist_without_a_persisted_run() -> None:
    with SessionLocal() as session:
        session.add(
            ArtifactMetadataRecord(
                id=_ARTIFACT_ID,
                kind="model",
                size=4,
                checksum=_CHECKSUM,
                block="train",
            )
        )
        session.commit()

    with SessionLocal() as session:
        artifact = session.get(ArtifactMetadataRecord, _ARTIFACT_ID)
        assert artifact is not None
        assert artifact.run_id is None


def test_a_block_instance_has_one_record_per_run() -> None:
    with SessionLocal() as session:
        session.add(_run())
        session.commit()

    with SessionLocal() as session:
        session.add(BlockRun(run_id=_RUN_ID, block="load", position=0, status=RunStatus.RUNNING))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
