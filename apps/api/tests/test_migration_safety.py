import sqlite3
from pathlib import Path

import pytest

from operad_studio.api.config import Settings
from operad_studio.migrations import runner
from operad_studio.paths import sqlite_url


@pytest.fixture
def database_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "app.db"
    url = sqlite_url(path)
    monkeypatch.setattr(runner, "get_settings", lambda: Settings(database_url=url))
    return path


def test_migration_refuses_unversioned_tables_without_changing_them(
    database_path: Path,
) -> None:
    with sqlite3.connect(database_path) as database:
        database.execute("CREATE TABLE projects (id TEXT PRIMARY KEY)")
        database.execute("INSERT INTO projects VALUES ('existing')")

    with pytest.raises(runner.MigrationError, match="no Alembic revision"):
        runner.migrate()

    with sqlite3.connect(database_path) as database:
        assert database.execute("SELECT id FROM projects").fetchone() == ("existing",)


def test_migration_refuses_unknown_revision_without_changing_it(database_path: Path) -> None:
    with sqlite3.connect(database_path) as database:
        database.execute("CREATE TABLE alembic_version (version_num VARCHAR(32))")
        database.execute("INSERT INTO alembic_version VALUES ('future_revision')")

    with pytest.raises(runner.MigrationError, match="future_revision"):
        runner.migrate()

    with sqlite3.connect(database_path) as database:
        assert database.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "future_revision",
        )
