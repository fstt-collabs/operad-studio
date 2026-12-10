"""Internal migration runner used by installers and dev tooling."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

from operad_studio.api.config import get_settings
from operad_studio.paths import get_paths

_DIRECTORY = Path(__file__).resolve().parent
RESET_STAGING_DIR = ".reset-data-pending"


class MigrationError(RuntimeError):
    """A database state that requires the user to choose a recovery path."""


class IncompatibleDatabaseError(MigrationError):
    """A database schema the current version cannot upgrade."""


def check_pending_reset(home: Path) -> None:
    staging = home / RESET_STAGING_DIR
    if staging.exists() or staging.is_symlink():
        raise MigrationError(
            f"A data reset was interrupted. Original data may be in {staging}. "
            "Recover it before retrying the installation."
        )


def migrate(*, reset_in_progress: bool = False) -> None:
    """Apply migrations to a fresh database without overwriting an unknown schema."""
    paths = get_paths()
    if not reset_in_progress:
        check_pending_reset(paths.home)
    paths.ensure()
    engine = create_engine(get_settings().database_url)
    try:
        with engine.begin() as connection:
            if connection.dialect.name == "sqlite":
                # Batch migrations rebuild tables that other run records reference.
                connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
                # SQLite otherwise may execute DDL outside the transaction.
                connection.exec_driver_sql("BEGIN IMMEDIATE")
            config = Config(attributes={"connection": connection})
            config.set_main_option("script_location", str(_DIRECTORY).replace("%", "%%"))
            database = "The configured database"
            if connection.dialect.name == "sqlite" and engine.url.database:
                database = f'SQLite database "{engine.url.database}"'

            revisions = MigrationContext.configure(connection).get_current_heads()
            if revisions:
                directory = ScriptDirectory.from_config(config)
                active_revisions = {revision.revision for revision in directory.walk_revisions()}
                unsupported = sorted(set(revisions) - active_revisions)
                if unsupported:
                    names = ", ".join(repr(revision) for revision in unsupported)
                    raise IncompatibleDatabaseError(
                        f"{database} has unsupported Alembic revision(s) {names}. "
                        "Restore a compatible backup or use the app version that created it."
                    )
            elif set(inspect(connection).get_table_names()) - {"alembic_version"}:
                raise IncompatibleDatabaseError(
                    f"{database} contains tables but has no Alembic revision. "
                    "It was left unchanged; restore a compatible backup or use a separate app home."
                )
            command.upgrade(config, "head")
    finally:
        engine.dispose()
