from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from operad_studio.paths import find_repo_root, get_paths, load_env_files, sqlite_url


class Settings(BaseSettings):
    """Runtime configuration. The process environment has the final say."""

    model_config = SettingsConfigDict(
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    log_level: str = "info"
    database_url: str = Field(default_factory=lambda: sqlite_url(get_paths().db_file))
    static_dir: Path | None = Field(
        default=None,
        validation_alias=AliasChoices("OPERAD_STUDIO_STATIC_DIR", "STATIC_DIR"),
    )
    cors_origins: list[str] = Field(default_factory=list)
    max_run_workers: int = Field(
        default=1,
        ge=1,
        validation_alias=AliasChoices("OPERAD_STUDIO_MAX_RUN_WORKERS", "MAX_RUN_WORKERS"),
    )

    show_test_blocks: bool = Field(
        default=False,
        validation_alias="OPERAD_STUDIO_SHOW_TEST_BLOCKS",
    )

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def resolved_static_dir(self) -> Path | None:
        """The directory containing the built SPA, if there is one.

        In a checkout the freshly built ``apps/web/dist`` wins. In an installed
        release the frontend is bundled inside the package.
        """

        if self.static_dir is not None:
            candidate = self.static_dir.expanduser()
            if (candidate / "index.html").is_file():
                return candidate
            return None

        root = find_repo_root()
        if root is not None:
            dist = root / "apps" / "web" / "dist"
            if (dist / "index.html").is_file():
                return dist

        bundled = Path(__file__).resolve().parents[1] / "static"
        if (bundled / "index.html").is_file():
            return bundled
        return None


@lru_cache
def get_settings() -> Settings:
    load_env_files()
    return Settings()
