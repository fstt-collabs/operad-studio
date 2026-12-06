"""Internal migration runner used by installers and dev tooling."""

from __future__ import annotations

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


def migration_config(connection: Connection, *, legacy: bool = False) -> Config:
    config = Config(attributes={"connection": connection})
    config.set_main_option("script_location", str(_DIRECTORY).replace("%", "%%"))
    if legacy:
        config.set_main_option("path_separator", "newline")
        config.set_main_option("version_locations", str(_DIRECTORY / "legacy").replace("%", "%%"))
    return config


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
            legacy_config = migration_config(connection, legacy=True)
            legacy_revisions = {
                revision.revision
                for revision in ScriptDirectory.from_config(legacy_config).walk_revisions()
            }
            heads = MigrationContext.configure(connection).get_current_heads()
            if len(heads) == 1 and heads[0] in legacy_revisions:
                _adopt_legacy_schema(connection, legacy_config)
            elif not heads and set(inspect(connection).get_table_names()) - {"alembic_version"}:
                raise RuntimeError(
                    "The database contains tables but has no Alembic revision. "
                    "Restore a valid backup or select a fresh app home."
                )
            command.upgrade(migration_config(connection), "head")
    finally:
        engine.dispose()
