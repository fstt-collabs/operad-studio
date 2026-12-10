from pathlib import Path

import pytest

from operad_studio import installer


@pytest.mark.parametrize(
    ("choice", "fails", "expected", "keeps_runtime"),
    [
        ("", False, 1, True),
        ("1", False, 0, True),
        ("2", False, 0, False),
        ("2", True, 1, True),
    ],
)
def test_repair_unmarked_install(tmp_path, monkeypatch, choice, fails, expected, keeps_runtime):
    home = tmp_path / "operad"
    tools = home / "tools"
    tools.mkdir(parents=True)
    (tools / "uv.exe").write_bytes(b"partial runtime")
    data = home / "data"
    data.mkdir()
    (data / "app.db").write_bytes(b"existing database")
    (home / "backups").mkdir()
    (home / "backups/archive.bak.zip").touch()
    monkeypatch.setattr(installer, "terminal_choice", lambda prompt: choice)
    monkeypatch.setattr(installer, "write_launchers", lambda *args: None)

    def install_release(*args):
        assert not (tools / "uv.exe").exists()
        if fails:
            raise installer.InstallError("download failed")
        return Path("unused")

    monkeypatch.setattr(installer, "release_install", install_release)
    wheel = tmp_path / "operad_studio-0.0.0.dev0-py3-none-any.whl"
    wheel.touch()
    argv = [
        "--release",
        "--home",
        str(home),
        "--bin-dir",
        str(home / "bin"),
        "--uv",
        str(tmp_path / "uv"),
        "--wheel",
        str(wheel),
        "--no-path",
    ]
    assert installer.main(argv) == expected
    assert (data / "app.db").read_bytes() == b"existing database"
    assert (home / "backups/archive.bak.zip").is_file()
    archives = list(home.glob(".operad-runtime-before-repair-*/tools/uv.exe"))
    if not choice:
        assert (tools / "uv.exe").is_file()
        assert not (home / installer.MARKER).exists()
        assert not archives
    else:
        assert (home / installer.MARKER).is_file()
        assert not (tools / "uv.exe").exists()
        assert bool(archives) is keeps_runtime
        if archives:
            assert archives[0].read_bytes() == b"partial runtime"
    if fails:

        def unexpected_prompt(prompt):
            pytest.fail(f"Retry prompted again: {prompt}")

        monkeypatch.setattr(installer, "terminal_choice", unexpected_prompt)
        monkeypatch.setattr(installer, "release_install", lambda *args: Path("unused"))
        assert installer.main(argv) == 0
        assert not archives[0].exists()


def test_repair_refuses_to_move_custom_database(tmp_path, monkeypatch):
    home = tmp_path / "home"
    cache = home / "cache"
    cache.mkdir(parents=True)
    database = cache / "app.db"
    database.touch()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database.as_posix()}")

    with pytest.raises(installer.InstallError, match="custom database"):
        installer.stage_runtime(home, [cache])
    assert database.is_file()
