import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from scripts import db_backup

from operad_studio.api.config import Settings
from operad_studio.paths import sqlite_url


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "configured home #1" / "data" / "app.db"
    monkeypatch.setattr(db_backup, "get_settings", lambda: Settings(database_url=sqlite_url(path)))
    return path


def make_database(path: Path) -> None:
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as database:
        database.execute("CREATE TABLE alembic_version (version_num VARCHAR(32))")
        database.execute("INSERT INTO alembic_version VALUES ('0009_run_created_at')")
        database.commit()


def test_backup_copies_database_without_advancing_revision(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_database(source)
    original = source.read_bytes()
    destination = tmp_path / "chosen backup directory"
    assert db_backup.main([str(destination)]) == 0

    (backup,) = destination.glob("*/app.db")
    assert re.fullmatch(r"app-\d{8}T\d{6}Z-.+", backup.parent.name)
    assert str(backup) in capsys.readouterr().out
    assert source.read_bytes() == original
    with closing(sqlite3.connect(backup)) as snapshot:
        assert snapshot.execute("SELECT version_num FROM alembic_version").fetchall() == [
            ("0009_run_created_at",)
        ]


def test_backup_includes_committed_wal_data(source: Path, tmp_path: Path) -> None:
    make_database(source)
    with closing(sqlite3.connect(source)) as database:
        database.execute("PRAGMA journal_mode=WAL")
        database.execute("PRAGMA wal_autocheckpoint=0")
        database.execute("CREATE TABLE projects (name TEXT)")
        database.execute("INSERT INTO projects VALUES ('Existing project')")
        database.commit()
        assert source.with_suffix(".db-wal").stat().st_size > 0

        destination = tmp_path / "snapshots"
        assert db_backup.main([str(destination)]) == 0
        (backup,) = destination.glob("*/app.db")
        assert list(backup.parent.iterdir()) == [backup]
        with closing(sqlite3.connect(backup)) as snapshot:
            assert snapshot.execute("SELECT name FROM projects").fetchall() == [
                ("Existing project",)
            ]


def test_repeated_backups_keep_earlier_snapshots(source: Path, tmp_path: Path) -> None:
    make_database(source)
    destination = tmp_path / "snapshots"
    assert db_backup.main([str(destination)]) == 0
    (first,) = destination.glob("*/app.db")
    original = first.read_bytes()
    assert db_backup.main([str(destination)]) == 0
    assert len(list(destination.glob("*/app.db"))) == 2
    assert first.read_bytes() == original


def test_missing_database_does_not_create_destination(source: Path, tmp_path: Path) -> None:
    destination = tmp_path / "missing"
    assert db_backup.main([str(destination)]) == 1
    assert not destination.exists()
    assert not source.parent.exists()


def test_invalid_database_leaves_no_partial_snapshot(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source.parent.mkdir(parents=True)
    source.write_bytes(b"not a SQLite database")
    destination = tmp_path / "snapshots"
    assert db_backup.main([str(destination)]) == 1
    assert "file is not a database" in capsys.readouterr().err
    assert list(destination.iterdir()) == []
    assert source.read_bytes() == b"not a SQLite database"
