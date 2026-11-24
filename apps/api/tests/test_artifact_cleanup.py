from pathlib import Path

from operad_studio.artifacts.cleanup import clean_orphans, clean_staging


def test_clean_staging_removes_stale_run_directories(tmp_path: Path) -> None:
    staging = tmp_path / "handoff" / "old-run"
    staging.mkdir(parents=True)
    (staging / "objects" / "id").parent.mkdir(parents=True)
    (staging / "objects" / "id").write_bytes(b"payload")

    assert clean_staging(tmp_path) == 1
    assert not (tmp_path / "handoff").exists()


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
