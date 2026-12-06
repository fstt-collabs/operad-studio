"""Internal migration runner used by installers and dev tooling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, inspect, text

from operad_studio.api.config import get_settings
from operad_studio.paths import get_paths

_DIRECTORY = Path(__file__).resolve().parent
_BASELINE = "0010_baseline"
_LEGACY_HEAD = "0010_normalize_pipeline_fk"


class MigrationError(RuntimeError):
    """A database state that requires the user to choose a recovery path."""


def migration_config(connection: Connection, *, legacy: bool = False) -> Config:
    config = Config(attributes={"connection": connection})
    config.set_main_option("script_location", str(_DIRECTORY).replace("%", "%%"))
    if legacy:
        config.set_main_option("path_separator", "newline")
        config.set_main_option("version_locations", str(_DIRECTORY / "legacy").replace("%", "%%"))
    return config


@dataclass(frozen=True)
class MigrationState:
    revisions: tuple[str, ...]
    target_revisions: tuple[str, ...]
    legacy: bool = False
    error: str | None = None


def inspect_migration(
    connection: Connection, config: Config, legacy_config: Config, database: str
) -> MigrationState:
    """Determine what the migration runner will do without changing the database."""
    directory = ScriptDirectory.from_config(config)
    target = tuple(sorted(directory.get_heads()))
    revisions = tuple(sorted(MigrationContext.configure(connection).get_current_heads()))
    legacy_revisions = {
        revision.revision
        for revision in ScriptDirectory.from_config(legacy_config).walk_revisions()
    }
    if len(revisions) == 1 and revisions[0] in legacy_revisions:
        return MigrationState(revisions, target, legacy=True)

    if revisions:
        active_revisions = {revision.revision for revision in directory.walk_revisions()}
        unsupported = sorted(set(revisions) - active_revisions)
        if unsupported:
            names = ", ".join(repr(revision) for revision in unsupported)
            return MigrationState(
                revisions,
                target,
                error=(
                    f"{database} has unsupported Alembic revision(s) {names}. "
                    "Open it with the version of Operad Studio that last migrated it, "
                    "or restore a compatible backup before retrying."
                ),
            )
    elif set(inspect(connection).get_table_names()) - {"alembic_version"}:
        return MigrationState(
            revisions,
            target,
            error=(
                f"{database} contains tables but has no Alembic revision. "
                "Restore a backup with its migration history, or choose a separate "
                "app home to start fresh."
            ),
        )
    return MigrationState(revisions, target)


def _adopt_legacy_schema(connection: Connection, legacy_config: Config) -> None:
    command.upgrade(legacy_config, _LEGACY_HEAD)
    connection.execute(
        text("UPDATE alembic_version SET version_num = :baseline WHERE version_num = :legacy"),
        {"baseline": _BASELINE, "legacy": _LEGACY_HEAD},
    )


def migrate() -> None:
    """Apply pending migrations and adopt supported legacy databases in place."""
    get_paths().ensure()
    engine = create_engine(get_settings().database_url)
    try:
        with engine.begin() as connection:
            if connection.dialect.name == "sqlite":
                # Batch migrations rebuild tables that other run records reference.
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                # SQLite otherwise may execute DDL outside the transaction.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            config = migration_config(connection)
            legacy_config = migration_config(connection, legacy=True)
            database = "The configured database"
            if connection.dialect.name == "sqlite" and engine.url.database:
                database = f'SQLite database "{engine.url.database}"'
            state = inspect_migration(connection, config, legacy_config, database)
            if state.error is not None:
                raise MigrationError(state.error)
            if state.legacy:
                _adopt_legacy_schema(connection, legacy_config)
            command.upgrade(config, "head")
    finally:
        engine.dispose()
