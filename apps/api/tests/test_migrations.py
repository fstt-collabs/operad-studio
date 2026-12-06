from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import Mock

import pytest
from alembic import command
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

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


@pytest.mark.parametrize("revision", LEGACY_REVISIONS)
def test_upgrade_legacy_database_preserves_rows(database: Engine, revision: str) -> None:
    with database.begin() as connection:
        command.upgrade(runner.migration_config(connection, legacy=True), revision)
        if revision != "0001_initial":
            connection.execute(
                text(
                    "INSERT INTO pipeline_runs (id, pipeline, status, started_at) "
                    "VALUES ('run', 'example', 'succeeded', '2026-11-22 10:00:00')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO block_runs (run_id, block, position, status, outputs) "
                    "VALUES ('run', 'source', 0, 'succeeded', '{}')"
                )
            )

    runner.migrate()
    runner.migrate()
    assert_schema(database)
    with database.connect() as connection:
        if revision != "0001_initial":
            assert connection.execute(text("SELECT pipeline FROM pipeline_runs")).scalar_one() == (
                "example"
            )
            assert connection.execute(text("SELECT block FROM block_runs")).scalar_one() == "source"
        if "0002" <= revision < "0009":
            assert (
                connection.execute(text("SELECT created_at FROM pipeline_runs")).scalar_one()
                == "2026-11-22 10:00:00"
            )


def test_unversioned_database_is_preserved(database: Engine) -> None:
    with database.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE projects (id TEXT PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO projects VALUES ('existing')")
    with pytest.raises(runner.MigrationError, match="no Alembic revision") as failure:
        runner.migrate()
    assert str(database.url.database) in str(failure.value)
    assert "choose a separate app home" in str(failure.value)
    with database.connect() as connection:
        assert inspect(connection).get_table_names() == ["projects"]
        assert connection.exec_driver_sql("SELECT id FROM projects").scalar_one() == "existing"


def test_unknown_revision_is_preserved(database: Engine) -> None:
    with database.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32))")
        connection.exec_driver_sql("INSERT INTO alembic_version VALUES ('other_revision')")
    with pytest.raises(runner.MigrationError, match="other_revision") as failure:
        runner.migrate()
    assert str(database.url.database) in str(failure.value)
    assert "version of Operad Studio that last migrated it" in str(failure.value)
    with database.connect() as connection:
        assert MigrationContext.configure(connection).get_current_heads() == ("other_revision",)


def test_failed_migration_rolls_back_schema(
    database: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade = command.upgrade

    def failing_upgrade(*args, **kwargs) -> None:
        upgrade(*args, **kwargs)
        raise RuntimeError("migration failed")

    with monkeypatch.context() as patch:
        patch.setattr(command, "upgrade", Mock(side_effect=failing_upgrade))
        with pytest.raises(RuntimeError, match="migration failed"):
            runner.migrate()

    assert inspect(database).get_table_names() == []
    runner.migrate()
    assert_schema(database)


def test_legacy_pipeline_link_retains_set_null_behavior(database: Engine) -> None:
    with database.begin() as connection:
        command.upgrade(runner.migration_config(connection, legacy=True), "0009_run_created_at")
        connection.exec_driver_sql(
            "INSERT INTO projects VALUES ('project', 'Project', '2026-11-22')"
        )
        connection.exec_driver_sql(
            "INSERT INTO pipelines VALUES "
            "('pipeline', 'project', 'Pipeline', '{}', '2026-11-22', '2026-11-22')"
        )
        connection.exec_driver_sql(
            "INSERT INTO pipeline_runs (id, project_id, pipeline, pipeline_id, status) "
            "VALUES ('run', 'project', 'Pipeline', 'pipeline', 'succeeded')"
        )
        connection.exec_driver_sql("INSERT INTO run_snapshots VALUES ('run', '{}', '{}')")
        connection.exec_driver_sql("INSERT INTO run_inputs VALUES ('run', 'data', 'file', NULL)")

    runner.migrate()

    with database.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("SELECT pipeline_id FROM pipeline_runs").scalar_one() == (
            "pipeline"
        )
        connection.exec_driver_sql("DELETE FROM pipelines WHERE id = 'pipeline'")
        assert (
            connection.exec_driver_sql("SELECT pipeline_id FROM pipeline_runs").scalar_one() is None
        )
        assert (
            connection.exec_driver_sql("SELECT resource_id FROM run_inputs").scalar_one() == "file"
        )


def test_concurrent_startups_share_one_baseline(database: Engine) -> None:
    start = Barrier(2)

    def migrate_together() -> None:
        start.wait(timeout=10)
        runner.migrate()

    with ThreadPoolExecutor(max_workers=2) as executor:
        migrations = [executor.submit(migrate_together) for _ in range(2)]
        for migration in migrations:
            migration.result(timeout=15)

    assert_schema(database)


@pytest.fixture(params=[None, "0009_run_created_at"], ids=["fresh", "upgraded"])
def populated_baseline(database: Engine, request: pytest.FixtureRequest):
    if request.param is not None:
        with database.begin() as connection:
            command.upgrade(runner.migration_config(connection, legacy=True), request.param)
    runner.migrate()
    with database.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys = ON")
        connection.exec_driver_sql(
            "INSERT INTO projects VALUES "
            "('project', 'Project', '2026-11-22'), ('other', 'Other project', '2026-11-22')"
        )
        connection.exec_driver_sql(
            "INSERT INTO pipelines VALUES "
            "('pipe', 'project', 'Pipeline', '{}', '2026-11-22', '2026-11-22')"
        )
        connection.exec_driver_sql(
            "INSERT INTO data_files VALUES "
            "('file', 'project', 'input.csv', 'input.csv', 4, 'sum', '2026-11-22')"
        )
        connection.exec_driver_sql(
            "INSERT INTO pipeline_runs "
            "(id, project_id, pipeline, pipeline_id, status, started_at, finished_at) VALUES "
            "('run', 'project', 'Pipeline', 'pipe', 'succeeded', '2026-11-22', '2026-11-22'), "
            "('standalone', NULL, 'Standalone', NULL, 'pending', NULL, NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO block_runs (run_id, block, position, status, outputs) "
            "VALUES ('run', 'source', 0, 'succeeded', '{}')"
        )
        connection.exec_driver_sql(
            "INSERT INTO run_events (run_id, at, kind, block, payload) "
            "VALUES ('run', '2026-11-22', 'progress', 'source', '{}')"
        )
        connection.exec_driver_sql("INSERT INTO run_snapshots VALUES ('run', '{}', '{}')")
        connection.exec_driver_sql("INSERT INTO run_inputs VALUES ('run', 'file', 'file', 'sum')")
        connection.exec_driver_sql(
            "INSERT INTO artifact_metadata VALUES ('artifact', 'output', 4, 'sum', 'source', 'run')"
        )
        yield connection


@pytest.mark.parametrize(
    ("statement", "query", "expected"),
    [
        pytest.param(
            "INSERT INTO projects VALUES ('duplicate', 'Project', '2026-11-22')",
            None,
            "UNIQUE constraint failed",
            id="project_names_are_unique",
        ),
        pytest.param(
            "INSERT INTO pipelines VALUES ('duplicate', 'project', 'Pipeline', '{}', "
            "'2026-11-22', '2026-11-22')",
            None,
            "UNIQUE constraint failed",
            id="pipeline_names_are_unique_within_a_project",
        ),
        pytest.param(
            "INSERT INTO pipelines VALUES ('duplicate', 'other', 'Pipeline', '{}', "
            "'2026-11-22', '2026-11-22')",
            "SELECT COUNT(*) FROM pipelines WHERE name = 'Pipeline'",
            2,
            id="pipeline_names_can_repeat_across_projects",
        ),
        pytest.param(
            "INSERT INTO data_files VALUES ('duplicate', 'project', 'input.csv', "
            "'other.csv', 4, 'sum', '2026-11-22')",
            None,
            "UNIQUE constraint failed",
            id="file_names_are_unique_within_a_project",
        ),
        pytest.param(
            "INSERT INTO data_files VALUES ('duplicate', 'other', 'input.csv', 'other.csv', "
            "4, 'sum', '2026-11-22')",
            "SELECT COUNT(*) FROM data_files WHERE name = 'input.csv'",
            2,
            id="file_names_can_repeat_across_projects",
        ),
        pytest.param(
            "INSERT INTO block_runs (run_id, block, position, status, outputs) VALUES "
            "('run', 'source', 1, 'pending', '{}')",
            None,
            "UNIQUE constraint failed",
            id="block_names_are_unique_within_a_run",
        ),
        pytest.param(
            "INSERT INTO block_runs (run_id, block, position, status, outputs) VALUES "
            "('standalone', 'source', 0, 'pending', '{}')",
            "SELECT COUNT(*) FROM block_runs WHERE block = 'source'",
            2,
            id="block_names_can_repeat_across_runs",
        ),
        pytest.param(
            "DELETE FROM projects WHERE id = 'project'",
            "SELECT COUNT(*) FROM pipelines WHERE project_id = 'project'",
            0,
            id="project_deletion_removes_pipelines",
        ),
        pytest.param(
            "DELETE FROM projects WHERE id = 'project'",
            "SELECT COUNT(*) FROM data_files WHERE project_id = 'project'",
            0,
            id="project_deletion_removes_data_files",
        ),
        pytest.param(
            "DELETE FROM projects WHERE id = 'project'",
            "SELECT COUNT(*) FROM pipeline_runs WHERE id = 'run'",
            0,
            id="project_deletion_removes_project_runs",
        ),
        pytest.param(
            "DELETE FROM projects WHERE id = 'project'",
            "SELECT COUNT(*) FROM pipeline_runs WHERE id = 'standalone'",
            1,
            id="project_deletion_keeps_standalone_runs",
        ),
        pytest.param(
            "DELETE FROM pipelines WHERE id = 'pipe'",
            "SELECT pipeline_id FROM pipeline_runs WHERE id = 'run'",
            None,
            id="pipeline_deletion_keeps_run_history",
        ),
        pytest.param(
            "DELETE FROM pipeline_runs WHERE id = 'run'",
            "SELECT COUNT(*) FROM block_runs WHERE run_id = 'run'",
            0,
            id="run_deletion_removes_block_records",
        ),
        pytest.param(
            "DELETE FROM pipeline_runs WHERE id = 'run'",
            "SELECT COUNT(*) FROM run_events WHERE run_id = 'run'",
            0,
            id="run_deletion_removes_events",
        ),
        pytest.param(
            "DELETE FROM pipeline_runs WHERE id = 'run'",
            "SELECT COUNT(*) FROM run_snapshots WHERE run_id = 'run'",
            0,
            id="run_deletion_removes_snapshots",
        ),
        pytest.param(
            "DELETE FROM pipeline_runs WHERE id = 'run'",
            "SELECT COUNT(*) FROM run_inputs WHERE run_id = 'run'",
            0,
            id="run_deletion_removes_input_records",
        ),
        pytest.param(
            "DELETE FROM pipeline_runs WHERE id = 'run'",
            "SELECT run_id FROM artifact_metadata WHERE id = 'artifact'",
            None,
            id="run_deletion_preserves_artifacts",
        ),
        pytest.param(
            "DELETE FROM run_snapshots WHERE run_id = 'run'",
            "SELECT COUNT(*) FROM run_inputs WHERE run_id = 'run'",
            0,
            id="snapshot_deletion_removes_inputs",
        ),
        pytest.param(
            "DELETE FROM run_snapshots WHERE run_id = 'run'",
            "SELECT COUNT(*) FROM pipeline_runs WHERE id = 'run'",
            1,
            id="snapshot_deletion_keeps_runs",
        ),
        pytest.param(
            "UPDATE pipelines SET project_id = 'missing' WHERE id = 'pipe'",
            None,
            "FOREIGN KEY constraint failed",
            id="pipeline_requires_an_existing_project",
        ),
        pytest.param(
            "UPDATE data_files SET project_id = 'missing' WHERE id = 'file'",
            None,
            "FOREIGN KEY constraint failed",
            id="file_requires_an_existing_project",
        ),
        pytest.param(
            "UPDATE pipeline_runs SET project_id = 'missing' WHERE id = 'run'",
            None,
            "FOREIGN KEY constraint failed",
            id="run_rejects_a_missing_project",
        ),
        pytest.param(
            "UPDATE pipeline_runs SET pipeline_id = 'missing' WHERE id = 'run'",
            None,
            "FOREIGN KEY constraint failed",
            id="run_rejects_a_missing_pipeline",
        ),
        pytest.param(
            "UPDATE block_runs SET run_id = 'missing' WHERE run_id = 'run'",
            None,
            "FOREIGN KEY constraint failed",
            id="block_requires_an_existing_run",
        ),
        pytest.param(
            "UPDATE run_events SET run_id = 'missing' WHERE run_id = 'run'",
            None,
            "FOREIGN KEY constraint failed",
            id="event_requires_an_existing_run",
        ),
        pytest.param(
            "INSERT INTO run_snapshots VALUES ('missing', '{}', '{}')",
            None,
            "FOREIGN KEY constraint failed",
            id="snapshot_requires_an_existing_run",
        ),
        pytest.param(
            "INSERT INTO run_inputs VALUES ('standalone', 'file', 'file', NULL)",
            None,
            "FOREIGN KEY constraint failed",
            id="input_requires_an_existing_snapshot",
        ),
        pytest.param(
            "UPDATE artifact_metadata SET run_id = 'missing' WHERE id = 'artifact'",
            None,
            "FOREIGN KEY constraint failed",
            id="artifact_rejects_a_missing_run",
        ),
        pytest.param(
            "INSERT INTO artifact_metadata VALUES ('unlinked', 'output', 4, 'sum', 'source', NULL)",
            "SELECT COUNT(*) FROM artifact_metadata WHERE run_id IS NULL",
            1,
            id="artifact_can_be_created_without_a_run",
        ),
        pytest.param(
            "INSERT INTO run_snapshots VALUES ('run', '{}', '{}')",
            None,
            "UNIQUE constraint failed",
            id="snapshot_is_unique_per_run",
        ),
        pytest.param(
            "INSERT INTO run_inputs VALUES ('run', 'file', 'file', 'second')",
            None,
            "UNIQUE constraint failed",
            id="input_identity_is_unique_within_a_snapshot",
        ),
        pytest.param(
            "INSERT INTO run_inputs VALUES ('run', 'artifact', 'file', NULL)",
            "SELECT COUNT(*) FROM run_inputs WHERE resource_id = 'file'",
            2,
            id="input_identity_includes_resource_kind",
        ),
        pytest.param(
            "INSERT INTO run_inputs VALUES ('run', 'file', 'different', NULL)",
            "SELECT COUNT(*) FROM run_inputs WHERE kind = 'file'",
            2,
            id="input_identity_includes_resource_id",
        ),
        pytest.param(
            "INSERT INTO run_snapshots VALUES ('standalone', '{}', '{}'); INSERT INTO "
            "run_inputs VALUES ('standalone', 'file', 'file', NULL)",
            "SELECT COUNT(*) FROM run_inputs WHERE resource_id = 'file'",
            2,
            id="input_identity_includes_the_run",
        ),
        pytest.param(
            "UPDATE run_inputs SET checksum = NULL WHERE run_id = 'run'",
            "SELECT checksum FROM run_inputs WHERE run_id = 'run'",
            None,
            id="input_checksum_can_be_unknown",
        ),
        pytest.param(
            "UPDATE run_events SET block = NULL WHERE run_id = 'run'",
            "SELECT block FROM run_events WHERE run_id = 'run'",
            None,
            id="event_can_belong_to_the_whole_run",
        ),
        pytest.param(
            "UPDATE pipeline_runs SET started_at = NULL WHERE id = 'run'",
            "SELECT started_at FROM pipeline_runs WHERE id = 'run'",
            None,
            id="queued_run_can_have_no_start_time",
        ),
        pytest.param(
            "UPDATE pipeline_runs SET finished_at = NULL WHERE id = 'run'",
            "SELECT finished_at FROM pipeline_runs WHERE id = 'run'",
            None,
            id="running_run_can_have_no_finish_time",
        ),
        pytest.param(
            "UPDATE block_runs SET outputs = NULL WHERE run_id = 'run'",
            None,
            "NOT NULL constraint failed",
            id="block_outputs_are_required",
        ),
        pytest.param(
            "UPDATE run_events SET payload = NULL WHERE run_id = 'run'",
            None,
            "NOT NULL constraint failed",
            id="event_payload_is_required",
        ),
    ],
)
def test_baseline_constraints_and_references(
    populated_baseline: Connection, statement: str, query: str | None, expected: object
) -> None:
    if query is None:
        with pytest.raises(IntegrityError, match=str(expected)):
            populated_baseline.exec_driver_sql(statement)
        return

    for command_text in statement.split("; "):
        populated_baseline.exec_driver_sql(command_text)
    assert populated_baseline.exec_driver_sql(query).scalar_one() == expected
