from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_script = Path(__file__).resolve().parents[3] / "scripts" / "db_wipe.py"
_spec = importlib.util.spec_from_file_location("db_wipe", _script)
assert _spec is not None and _spec.loader is not None
db_wipe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(db_wipe)


def _wipe(url: str, *, yes: bool = True) -> int:
    settings = SimpleNamespace(is_sqlite=url.startswith("sqlite"), database_url=url)
    with mock.patch.object(db_wipe, "get_settings", return_value=settings):
        return db_wipe.main(["--yes"] if yes else [])


def test_db_wipe_removes_sqlite_files_only(tmp_path) -> None:
    db = tmp_path / "app.db"
    db.write_bytes(b"database")
    wal = tmp_path / "app.db-wal"
    wal.write_bytes(b"wal")
    shm = tmp_path / "app.db-shm"
    shm.write_bytes(b"shm")
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    (artifacts / "object").write_bytes(b"kept")

    assert _wipe(f"sqlite:///{db}") == 0

    assert not db.exists()
    assert not wal.exists()
    assert not shm.exists()
    assert (artifacts / "object").read_bytes() == b"kept"


def test_db_wipe_without_a_database_is_a_no_op(tmp_path) -> None:
    assert _wipe(f"sqlite:///{tmp_path / 'missing.db'}") == 0


def test_db_wipe_refuses_non_file_databases() -> None:
    assert _wipe("postgresql://localhost/operad") == 1
    assert _wipe("sqlite:///:memory:") == 1


def test_db_wipe_keeps_files_when_not_confirmed(tmp_path) -> None:
    db = tmp_path / "app.db"
    db.write_bytes(b"database")

    with mock.patch("builtins.input", return_value="n"):
        assert _wipe(f"sqlite:///{db}", yes=False) == 1

    assert db.read_bytes() == b"database"
