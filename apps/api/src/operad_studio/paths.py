"""Filesystem layout for the local app.

Everything Operad Studio writes lives under one home directory so a checkout
or a release can be replaced without touching user data. The defaults follow
each platform's conventions and every directory can be overridden with an
``OPERAD_STUDIO_*_DIR`` environment variable.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "operad-studio"

_ENV_LOADED = False


def _expand(value: str) -> Path:
    return Path(value).expanduser().resolve()


def _default_home() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / APP_NAME
        return Path.home() / "AppData" / "Local" / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    base = os.environ.get("XDG_DATA_HOME")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


def _default_config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NAME
        return _default_home() / "config"
    if sys.platform == "darwin":
        return _default_home() / "config"
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name, "").strip()
    return _expand(value) if value else default


def find_repo_root() -> Path | None:
    """Return the checkout root when running from a source tree.

    Installed releases return ``None``. ``OPERAD_STUDIO_ROOT`` can point the
    CLI at a checkout explicitly (this is what the dev launcher writes).
    """

    override = os.environ.get("OPERAD_STUDIO_ROOT", "").strip()
    if override:
        candidate = Path(override).expanduser()
        if (candidate / "apps" / "api" / "pyproject.toml").is_file():
            return candidate.resolve()

    for parent in Path(__file__).resolve().parents:
        if (parent / "apps" / "api" / "pyproject.toml").is_file():
            return parent
    return None


def load_env_files() -> None:
    """Load ``.env`` / ``.env.local`` from the checkout, once.

    The CLI and the server share configuration. Existing process variables
    always win, and an installed release has no checkout to read from.
    """

    global _ENV_LOADED
    if _ENV_LOADED:
        return
    _ENV_LOADED = True

    root = find_repo_root()
    if root is None:
        return

    for name in (".env", ".env.local"):
        path = root / name
        if not path.is_file():
            continue
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].lstrip()
            key, separator, value = line.partition("=")
            if not separator:
                continue
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)


def sqlite_url(path: Path) -> str:
    """Build a SQLAlchemy SQLite URL from an absolute path."""

    from sqlalchemy.engine import URL

    return URL.create("sqlite", database=str(path.expanduser().resolve())).render_as_string(
        hide_password=False
    )


@dataclass(frozen=True)
class AppPaths:
    """Resolved directories used by the app and the CLI."""

    home: Path
    data: Path
    projects: Path
    models: Path
    outputs: Path
    cache: Path
    logs: Path
    config: Path
    tools: Path

    @property
    def db_file(self) -> Path:
        return self.data / "app.db"

    @property
    def database_url(self) -> str:
        return sqlite_url(self.db_file)

    @property
    def artifacts(self) -> Path:
        return self.data / "artifacts"

    def ensure(self) -> AppPaths:
        for path in (
            self.home,
            self.data,
            self.artifacts,
            self.projects,
            self.models,
            self.outputs,
            self.cache,
            self.logs,
            self.config,
            self.tools,
        ):
            path.mkdir(parents=True, exist_ok=True)
        return self

    def as_dict(self) -> dict[str, str]:
        return {
            "home": str(self.home),
            "data": str(self.data),
            "database": str(self.db_file),
            "artifacts": str(self.artifacts),
            "projects": str(self.projects),
            "models": str(self.models),
            "outputs": str(self.outputs),
            "cache": str(self.cache),
            "logs": str(self.logs),
            "config": str(self.config),
            "tools": str(self.tools),
        }


def get_paths() -> AppPaths:
    """Resolve the app layout, honouring ``OPERAD_STUDIO_*`` overrides."""

    load_env_files()

    home_env = os.environ.get("OPERAD_STUDIO_HOME", "").strip()
    home = _expand(home_env) if home_env else _default_home()
    config_default = home / "config" if home_env else _default_config_dir()

    return AppPaths(
        home=home,
        data=_env_path("OPERAD_STUDIO_DATA_DIR", home / "data"),
        projects=_env_path("OPERAD_STUDIO_PROJECTS_DIR", home / "projects"),
        models=_env_path("OPERAD_STUDIO_MODELS_DIR", home / "models"),
        outputs=_env_path("OPERAD_STUDIO_OUTPUTS_DIR", home / "outputs"),
        cache=_env_path("OPERAD_STUDIO_CACHE_DIR", home / "cache"),
        logs=_env_path("OPERAD_STUDIO_LOGS_DIR", home / "logs"),
        config=_env_path("OPERAD_STUDIO_CONFIG_DIR", config_default),
        tools=_env_path("OPERAD_STUDIO_TOOLS_DIR", home / "tools"),
    )
