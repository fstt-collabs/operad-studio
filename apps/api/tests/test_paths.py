from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from operad_studio.paths import get_paths, sqlite_url


def _clear_overrides(monkeypatch) -> None:
    for name in (
        "OPERAD_STUDIO_DATA_DIR",
        "OPERAD_STUDIO_PROJECTS_DIR",
        "OPERAD_STUDIO_MODELS_DIR",
        "OPERAD_STUDIO_OUTPUTS_DIR",
        "OPERAD_STUDIO_CACHE_DIR",
        "OPERAD_STUDIO_LOGS_DIR",
        "OPERAD_STUDIO_CONFIG_DIR",
        "OPERAD_STUDIO_TOOLS_DIR",
    ):
        monkeypatch.delenv(name, raising=False)


def test_home_defines_the_layout(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    _clear_overrides(monkeypatch)

    paths = get_paths()

    assert paths.home == tmp_path
    assert paths.data == tmp_path / "data"
    assert paths.projects == tmp_path / "projects"
    assert paths.models == tmp_path / "models"
    assert paths.outputs == tmp_path / "outputs"
    assert paths.cache == tmp_path / "cache"
    assert paths.logs == tmp_path / "logs"
    assert paths.config == tmp_path / "config"
    assert paths.tools == tmp_path / "tools"
    assert paths.db_file == tmp_path / "data" / "app.db"
    assert paths.database_url == sqlite_url(tmp_path / "data" / "app.db")
    assert paths.artifacts == tmp_path / "data" / "artifacts"


def test_directories_are_created(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path / "home"))
    _clear_overrides(monkeypatch)

    get_paths().ensure()

    home = tmp_path / "home"
    assert (home / "data" / "artifacts").is_dir()
    for name in ("data", "projects", "models", "outputs", "cache", "logs", "config", "tools"):
        assert (home / name).is_dir()


def test_explicit_overrides(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path / "home"))
    _clear_overrides(monkeypatch)
    monkeypatch.setenv("OPERAD_STUDIO_DATA_DIR", str(tmp_path / "database"))
    monkeypatch.setenv("OPERAD_STUDIO_PROJECTS_DIR", str(tmp_path / "workspaces"))

    paths = get_paths()

    assert paths.data == tmp_path / "database"
    assert paths.projects == tmp_path / "workspaces"
    assert paths.db_file == tmp_path / "database" / "app.db"


def test_sqlite_url_quotes_special_characters(tmp_path: Path) -> None:
    path = tmp_path / "a#b%c" / "app.db"
    path.parent.mkdir()

    assert make_url(sqlite_url(path)).database == str(path.resolve())

    engine = create_engine(sqlite_url(path))
    with engine.connect():
        pass
    assert path.is_file()


def test_sqlite_url_preserves_question_mark_in_database_name(tmp_path: Path) -> None:
    path = tmp_path / "a?b.db"
    assert make_url(sqlite_url(path)).database == str(path.resolve())
