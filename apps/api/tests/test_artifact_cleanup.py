from pathlib import Path

from operad_studio.api.db import SessionLocal
from operad_studio.artifacts.cleanup import clean_orphans, discard_run_artifacts
from operad_studio.migrations.runner import migrate


def test_clean_orphans_removes_files_without_a_counterpart(tmp_path: Path) -> None:
    objects = tmp_path / "objects"
    metadata = tmp_path / "metadata"
    objects.mkdir()
    metadata.mkdir()
    (objects / "good").write_bytes(b"payload")
    (metadata / "good.json").write_text("{}")
    (objects / "partial").write_bytes(b"payload")
    (metadata / "stale.json").write_text("{}")

    assert clean_orphans(tmp_path) == 2
    assert (objects / "good").is_file()
    assert (metadata / "good.json").is_file()
    assert not (objects / "partial").exists()
    assert not (metadata / "stale.json").exists()


def test_clean_orphans_tolerates_stray_directories(tmp_path: Path) -> None:
    objects = tmp_path / "objects"
    metadata = tmp_path / "metadata"
    (objects / "subdir").mkdir(parents=True)
    (metadata / "dir.json").mkdir(parents=True)
    (objects / "partial").write_bytes(b"payload")

    assert clean_orphans(tmp_path) == 1
    assert (objects / "subdir").is_dir()
    assert (metadata / "dir.json").is_dir()
    assert not (objects / "partial").exists()


def test_discard_run_artifacts_tolerates_non_dict_metadata(tmp_path: Path) -> None:
    migrate()
    metadata = tmp_path / "metadata"
    metadata.mkdir()
    (metadata / "bad.json").write_text("[]")
    (metadata / "other.json").write_text('{"run": "someone-else"}')

    assert discard_run_artifacts(tmp_path, SessionLocal, "run-1") == 0
    assert (metadata / "bad.json").is_file()
