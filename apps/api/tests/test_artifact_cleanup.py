from pathlib import Path

from operad_studio.artifacts.cleanup import clean_orphans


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
