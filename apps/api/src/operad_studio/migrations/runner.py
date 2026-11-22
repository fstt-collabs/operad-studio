"""Internal migration runner used by installers and dev tooling."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from operad_studio.api.config import get_settings
from operad_studio.paths import get_paths


def migrate() -> None:
    """Apply all pending migrations to the configured database."""
    get_paths().ensure()
    settings = get_settings()
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).resolve().parent))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(config, "head")
