from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.migration import MigrationContext
from scripts import db_status
from sqlalchemy import create_engine

from operad_studio.api.config import Settings
from operad_studio.migrations import runner
from operad_studio.paths import sqlite_url


@pytest.fixture
def configured_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    home = tmp_path / "unused home"
    path = tmp_path / "custom database #1" / "status.db"
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(home))
    monkeypatch.setenv("DATABASE_URL", sqlite_url(path))
    runner.get_settings.cache_clear()
    try:
        yield path
    finally:
        runner.get_settings.cache_clear()


def test_status_of_missing_database_creates_nothing(
    configured_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert db_status.main() == 0
    result = capsys.readouterr()
    assert str(configured_database) in result.out
    assert "Revision: none" in result.out
    assert "will create a fresh database" in result.out
    assert list(configured_database.parent.parent.iterdir()) == []


def test_status_of_current_database_reports_target(
    configured_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configured_database.parent.mkdir()
    runner.migrate()

    assert db_status.main() == 0
    result = capsys.readouterr()
    assert "Revision: 0010_baseline" in result.out
    assert "Target: 0010_baseline" in result.out
    assert "is up to date" in result.out


def test_status_of_legacy_database_leaves_revision_unchanged(
    configured_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    configured_database.parent.mkdir()
    engine = create_engine(sqlite_url(configured_database))
    try:
        with engine.begin() as connection:
            command.upgrade(runner.migration_config(connection, legacy=True), "0009_run_created_at")

        before = configured_database.read_bytes()
        assert db_status.main() == 0
        assert configured_database.read_bytes() == before

        observed = capsys.readouterr().out
        assert "Revision: 0009_run_created_at" in observed
        assert "upgrade this legacy database in place" in observed
        with engine.connect() as connection:
            assert MigrationContext.configure(connection).get_current_heads() == (
                "0009_run_created_at",
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("statements", "detail"),
    [
        (
            [
                "CREATE TABLE alembic_version (version_num VARCHAR(32))",
                "INSERT INTO alembic_version VALUES ('future_schema')",
            ],
            "future_schema",
        ),
        (["CREATE TABLE projects (id TEXT PRIMARY KEY)"], "no Alembic revision"),
    ],
)
def test_status_of_blocked_database_reports_recovery(
    configured_database: Path,
    capsys: pytest.CaptureFixture[str],
    statements: list[str],
    detail: str,
) -> None:
    configured_database.parent.mkdir()
    engine = create_engine(sqlite_url(configured_database))
    try:
        with engine.begin() as connection:
            for statement in statements:
                connection.exec_driver_sql(statement)
    finally:
        engine.dispose()

    assert db_status.main() == 1
    result = capsys.readouterr()
    assert str(configured_database) in result.out
    assert "Target: 0010_baseline" in result.out
    assert "migration blocked" in result.err
    assert detail in result.err


@pytest.mark.parametrize(
    "url", ["invalid", "sqlite:///:memory:", "sqlite:///file:data.db?uri=true"]
)
def test_status_rejects_unsupported_url(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], url: str
) -> None:
    monkeypatch.setattr(db_status, "get_settings", lambda: Settings(database_url=url))
    assert db_status.main() == 1
    assert "SQLite" in capsys.readouterr().err
