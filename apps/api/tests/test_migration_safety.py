import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest

from operad_studio import backup
from operad_studio.api.config import Settings
from operad_studio.cli.update import release_app_lock
from operad_studio.migrations import recovery, runner
from operad_studio.paths import sqlite_url
from operad_studio.releases import ReleaseError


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


@pytest.fixture
def release_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    (tmp_path / "app").mkdir()
    settings = Settings(database_url=sqlite_url(tmp_path / "data" / "app.db"))
    monkeypatch.setattr(runner, "get_settings", lambda: settings)
    monkeypatch.setattr(backup, "get_settings", lambda: settings)
    for name in ("data", "projects", "models", "outputs", "config"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "keep").touch()
    return tmp_path


def _create_older_database(home: Path) -> None:
    with sqlite3.connect(home / "data" / "app.db") as database:
        database.execute("CREATE TABLE alembic_version (version_num VARCHAR(32))")
        database.execute("INSERT INTO alembic_version VALUES ('0013_run_requests')")


def test_migration_command_signals_when_the_installer_can_offer_reset(release_home: Path) -> None:
    _create_older_database(release_home)

    result = subprocess.run(
        [sys.executable, "-m", "operad_studio.migrations"],
        env={**os.environ, "DATABASE_URL": sqlite_url(release_home / "data" / "app.db")},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 3
    assert "unsupported Alembic revision" in result.stderr
    assert "--reset" in result.stderr
    assert (release_home / "projects" / "keep").exists()


def test_explicit_reset_replaces_incompatible_data_only(release_home: Path) -> None:
    _create_older_database(release_home)

    recovery.migrate_with_reset()

    with sqlite3.connect(release_home / "data" / "app.db") as database:
        assert database.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0001_baseline",
        )
    for name in ("data", "projects", "models", "outputs"):
        assert not (release_home / name / "keep").exists()
    assert (release_home / "config" / "keep").exists()
    assert not list(release_home.glob(".reset-data-*"))


def test_reset_backup_includes_old_database_and_project_files(release_home: Path) -> None:
    _create_older_database(release_home)
    project = release_home / "projects" / "keep"
    project.write_text("project data", encoding="utf-8")

    recovery.migrate_with_reset(backup=True)

    assert not project.exists()
    (backup_path,) = (release_home / "backups").glob("*.bak.zip")
    with ZipFile(backup_path) as archive:
        assert archive.read("projects/keep") == b"project data"
        snapshot = release_home / "backup-check.db"
        snapshot.write_bytes(archive.read("data/app.db"))
    with sqlite3.connect(snapshot) as database:
        assert database.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0013_run_requests",
        )


def test_failed_backup_does_not_reset_data(release_home: Path) -> None:
    _create_older_database(release_home)
    (release_home / "backups").touch()

    with pytest.raises(backup.BackupError, match="Could not create the data backup"):
        recovery.migrate_with_reset(backup=True)

    assert (release_home / "projects" / "keep").exists()
    with sqlite3.connect(release_home / "data" / "app.db") as database:
        assert database.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0013_run_requests",
        )


def test_explicit_reset_cleans_an_already_compatible_install(release_home: Path) -> None:
    runner.migrate()

    recovery.migrate_with_reset()

    assert not (release_home / "projects" / "keep").exists()


def test_failed_reset_restores_old_data(
    release_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _create_older_database(release_home)

    def fail_fresh_migration(*, reset_in_progress: bool = False) -> None:
        runner.migrate(reset_in_progress=reset_in_progress)
        raise RuntimeError("fresh migration failed")

    monkeypatch.setattr(recovery, "migrate", fail_fresh_migration)
    with pytest.raises(RuntimeError, match="fresh migration failed"):
        recovery.migrate_with_reset()

    with sqlite3.connect(release_home / "data" / "app.db") as database:
        assert database.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0013_run_requests",
        )
    for name in ("data", "projects", "models", "outputs"):
        assert (release_home / name / "keep").exists()
    assert not list(release_home.glob(".reset-data-*"))


def test_reset_refuses_custom_data_directory(
    release_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom = release_home / "other-data"
    custom.mkdir()
    (custom / "keep").touch()
    monkeypatch.setenv("OPERAD_STUDIO_DATA_DIR", str(custom))

    with pytest.raises(backup.BackupError, match="default data directories"):
        recovery.migrate_with_reset()

    assert (custom / "keep").exists()
    assert (release_home / "projects" / "keep").exists()


def test_reset_refuses_while_app_is_running(release_home: Path) -> None:
    _create_older_database(release_home)

    with release_app_lock(release_home), pytest.raises(ReleaseError, match="Stop Operad Studio"):
        recovery.migrate_with_reset()

    assert (release_home / "projects" / "keep").exists()


def test_interrupted_reset_blocks_install_until_data_is_recovered(release_home: Path) -> None:
    staging = release_home / runner.RESET_STAGING_DIR
    staging.mkdir()
    (release_home / "data").rename(staging / "data")

    for migrate in (runner.migrate, recovery.migrate_with_reset):
        with pytest.raises(runner.MigrationError, match="A data reset was interrupted"):
            migrate()

    assert (staging / "data" / "keep").exists()
    assert not (release_home / "data").exists()
