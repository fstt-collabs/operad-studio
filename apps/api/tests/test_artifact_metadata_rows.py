import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import ArtifactMetadataRecord, PipelineRun
from operad_studio.artifacts.cleanup import clean_artifact_rows, discard_run_artifacts
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines.models import RunStatus

_RUN_ID = "a" * 32
_ARTIFACT_ID = "b" * 32


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture(autouse=True)
def _clean_rows() -> Iterator[None]:
    with SessionLocal() as session:
        session.execute(delete(ArtifactMetadataRecord))
        session.execute(delete(PipelineRun))
        session.commit()
    yield
    with SessionLocal() as session:
        session.execute(delete(ArtifactMetadataRecord))
        session.execute(delete(PipelineRun))
        session.commit()


def _row(artifact_id: str) -> ArtifactMetadataRecord | None:
    with SessionLocal() as session:
        return session.scalar(
            select(ArtifactMetadataRecord).where(ArtifactMetadataRecord.id == artifact_id)
        )


def test_clean_artifact_rows_drops_rows_without_files(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)
    ref = store.write(b"model bytes", kind="model", block="train", run="run")
    assert _row(ref.id) is not None

    (tmp_path / "objects" / ref.id).unlink()

    assert clean_artifact_rows(tmp_path, SessionLocal) == 1
    assert _row(ref.id) is None


def test_discard_run_artifacts_removes_even_complete_ones_from_that_run(tmp_path: Path) -> None:
    with SessionLocal() as session:
        session.add(PipelineRun(id=_RUN_ID, pipeline="demo", status=RunStatus.PENDING))
        session.commit()
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)
    cancelled = store.write(b"model bytes", kind="model", block="train", run=_RUN_ID)
    other = store.write(b"other bytes", kind="model", block="train", run="unrelated-run")

    assert discard_run_artifacts(tmp_path, SessionLocal, _RUN_ID) == 1
    assert _row(cancelled.id) is None
    assert not (tmp_path / "objects" / cancelled.id).exists()
    assert not (tmp_path / "metadata" / f"{cancelled.id}.json").exists()
    assert _row(other.id) is not None
    assert (tmp_path / "objects" / other.id).is_file()
    assert discard_run_artifacts(tmp_path, SessionLocal, _RUN_ID) == 0


def test_write_records_metadata_in_sqlite(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)

    ref = store.write(b"model bytes", kind="model", block="train", run="unpersisted-run")

    row = _row(ref.id)
    assert row is not None
    assert (row.kind, row.size, row.checksum, row.block) == (
        "model",
        11,
        hashlib.sha256(b"model bytes").hexdigest(),
        "train",
    )
    assert row.run_id is None


def test_write_links_an_artifact_to_a_persisted_run(tmp_path: Path) -> None:
    with SessionLocal() as session:
        session.add(PipelineRun(id=_RUN_ID, pipeline="demo", status=RunStatus.PENDING))
        session.commit()
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)

    ref = store.write(b"model bytes", kind="model", block="train", run=_RUN_ID)

    row = _row(ref.id)
    assert row is not None
    assert row.run_id == _RUN_ID


def test_row_matches_the_metadata_json_file(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)

    ref = store.write(b"model bytes", kind="model", block="train", run="run-1")
    written = json.loads((tmp_path / "metadata" / f"{ref.id}.json").read_text())
    row = _row(ref.id)
    assert row is not None

    assert written["id"] == row.id
    assert written["kind"] == row.kind
    assert written["size"] == row.size
    assert written["checksum"] == row.checksum
    assert written["block"] == row.block


def test_a_failed_row_write_removes_the_files(tmp_path: Path) -> None:
    with SessionLocal() as session:
        session.add(
            ArtifactMetadataRecord(
                id=_ARTIFACT_ID,
                kind="model",
                size=1,
                checksum="c" * 64,
                block="train",
            )
        )
        session.commit()
    store = ArtifactStore(tmp_path, session_factory=SessionLocal)
    fake = patch("operad_studio.artifacts.store.uuid.uuid4")
    with fake as uuid4:
        uuid4.return_value.hex = _ARTIFACT_ID
        with pytest.raises(IntegrityError):
            store.write(b"model bytes", kind="model", block="train", run="run-1")

    assert not (tmp_path / "objects" / _ARTIFACT_ID).exists()
    assert not (tmp_path / "metadata" / f"{_ARTIFACT_ID}.json").exists()


def test_store_without_a_session_factory_stays_file_only(tmp_path: Path) -> None:
    ref = ArtifactStore(tmp_path).write(b"data", kind="model", block="train", run="run-1")

    assert _row(ref.id) is None
