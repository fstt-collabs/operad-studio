from pathlib import Path

import pytest
from scripts import db_wipe

from operad_studio.api.config import Settings
from operad_studio.paths import get_paths, sqlite_url


@pytest.fixture
def development_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / ".operad-dev"
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(home))
    monkeypatch.delenv("OPERAD_STUDIO_DATA_DIR", raising=False)
    monkeypatch.setattr(db_wipe, "find_repo_root", lambda: tmp_path)
    monkeypatch.setattr(
        db_wipe, "get_settings", lambda: Settings(database_url=get_paths().database_url)
    )
    (home / "data").mkdir(parents=True)
    return home


def test_wipe_removes_only_database_and_sidecars(development_home: Path) -> None:
    data = development_home / "data"
    files = [data / name for name in ("app.db", "app.db-wal", "app.db-shm", "app.db-journal")]
    artifact = data / "artifact.json"
    for path in [*files, artifact]:
        path.write_text("example", encoding="utf-8")

    assert db_wipe.main(["--yes"]) == 0
    assert all(not path.exists() for path in files)
    assert artifact.read_text(encoding="utf-8") == "example"


def test_wipe_refuses_other_home(development_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    user_home = development_home.parent / "user-home"
    database = user_home / "data" / "app.db"
    database.parent.mkdir(parents=True)
    database.touch()
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(user_home))

    assert db_wipe.main(["--yes"]) == 1
    assert database.is_file()


def test_wipe_refuses_database_override(
    development_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = development_home.parent / "app.db"
    database.touch()
    monkeypatch.setattr(
        db_wipe, "get_settings", lambda: Settings(database_url=sqlite_url(database))
    )

    assert db_wipe.main(["--yes"]) == 1
    assert database.is_file()


def test_wipe_requires_confirmation(
    development_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = development_home / "data" / "app.db"
    database.touch()
    monkeypatch.setattr("builtins.input", lambda _: "no")

    assert db_wipe.main([]) == 1
    assert database.is_file()


def test_wipe_missing_database_is_a_no_op(development_home: Path) -> None:
    assert db_wipe.main(["--yes"]) == 0


@pytest.mark.parametrize("url", ["postgresql://localhost/operad", "sqlite:///:memory:"])
def test_wipe_refuses_non_file_urls(
    development_home: Path, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setattr(db_wipe, "get_settings", lambda: Settings(database_url=url))
    assert db_wipe.main(["--yes"]) == 1


def test_wipe_reports_a_malformed_database_url(
    development_home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    database = development_home / "data" / "app.db"
    database.touch()
    monkeypatch.setattr(
        db_wipe, "get_settings", lambda: Settings(database_url="invalid database URL")
    )

    assert db_wipe.main(["--yes"]) == 1
    assert "requires a valid SQLite database URL" in capsys.readouterr().err
    assert database.is_file()
