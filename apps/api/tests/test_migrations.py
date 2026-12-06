from pathlib import Path

import pytest
from alembic import command
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine

from operad_studio.api.config import Settings
from operad_studio.migrations import runner
from operad_studio.paths import sqlite_url

LEGACY_REVISIONS = (
    "0001_initial",
    "0002_run_schema",
    "0003_project_schema",
    "0004_pipeline_schema",
    "0005_data_file_schema",
    "0006_run_project_schema",
    "0007_run_pipeline",
    "0008_run_snapshots",
    "0009_run_created_at",
)


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    url = sqlite_url(tmp_path / "app.db")
    monkeypatch.setattr(runner, "get_settings", lambda: Settings(database_url=url))
    engine = create_engine(url)
    try:
        yield engine
    finally:
        engine.dispose()


def assert_schema(database: Engine) -> None:
    with database.connect() as connection:
        assert MigrationContext.configure(connection).get_current_heads() == ("0010_baseline",)
        command.check(runner.migration_config(connection))


def test_fresh_install_matches_models(database: Engine) -> None:
    runner.migrate()
    runner.migrate()
    assert_schema(database)
