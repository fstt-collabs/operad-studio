from __future__ import annotations

import argparse
import importlib
from argparse import Namespace
from pathlib import Path
from unittest import mock

import pytest

from operad_studio.installer import InstallError, remove_tree

cli_main = importlib.import_module("operad_studio.cli.main")


def test_cli_only_exposes_end_user_commands() -> None:
    parser = cli_main._build_parser()
    subcommands = next(
        action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
    )

    assert set(subcommands.choices) == {
        "paths",
        "doctor",
        "start",
        "mcp",
        "version",
        "update",
        "uninstall",
    }


def test_windows_batch_shim_keeps_quoted_paths() -> None:
    command = [
        r"C:\Program Files\nodejs\npm.CMD",
        "run",
        "dev",
        "--",
        "--host",
        "127.0.0.1",
    ]

    with (
        mock.patch.object(cli_main.os, "name", "nt"),
        mock.patch.dict(cli_main.os.environ, {"COMSPEC": r"C:\Windows\System32\cmd.exe"}),
    ):
        resolved = cli_main._platform_command(command)

    assert resolved == (
        r"C:\Windows\System32\cmd.exe /d /s /c "
        r'""C:\Program Files\nodejs\npm.CMD" run dev -- --host 127.0.0.1"'
    )


def _fake_install(tmp_path, *, mode: str = "release"):
    home = tmp_path / "home"
    (home / "app").mkdir(parents=True)
    (home / "data").mkdir()
    (home / ".operad-studio-install").write_text(f"mode={mode}\n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    launcher = bin_dir / "operad"
    launcher.write_text(
        f'export OPERAD_STUDIO_HOME="${{OPERAD_STUDIO_HOME:-{home}}}"\n', encoding="utf-8"
    )
    return home, launcher


def _uninstall(tmp_path, home, *, data: bool = False) -> int:
    with (
        mock.patch.object(cli_main, "find_repo_root", return_value=None),
        mock.patch.dict(
            cli_main.os.environ,
            {"OPERAD_STUDIO_HOME": str(home), "OPERAD_BIN_DIR": str(tmp_path / "bin")},
        ),
    ):
        return cli_main._cmd_uninstall(Namespace(data=data, yes=True))


def test_uninstall_refuses_without_a_marker(tmp_path) -> None:
    home = tmp_path / "home"
    (home / "data").mkdir(parents=True)

    assert _uninstall(tmp_path, home) == 1
    assert (home / "data").is_dir()


def test_uninstall_keeps_data_by_default(tmp_path) -> None:
    home, launcher = _fake_install(tmp_path)

    assert _uninstall(tmp_path, home) == 0
    assert not (home / "app").exists()
    assert not launcher.exists()
    assert not (home / ".operad-studio-install").exists()
    assert (home / "data").is_dir()


def test_uninstall_can_remove_data(tmp_path) -> None:
    home, _ = _fake_install(tmp_path)
    backup = home / "backups" / "project.bak.zip"
    backup.parent.mkdir()
    backup.touch()

    assert _uninstall(tmp_path, home, data=True) == 0
    assert not (home / "data").exists()
    assert backup.is_file()


def test_incomplete_uninstall_keeps_launcher_and_marker(tmp_path, capsys) -> None:
    home, launcher = _fake_install(tmp_path)

    with mock.patch.object(cli_main.shutil, "rmtree", side_effect=PermissionError("locked file")):
        assert _uninstall(tmp_path, home) == 1

    output = capsys.readouterr()
    assert "locked file" in output.err
    assert "Operad Studio uninstalled." not in output.out
    assert launcher.is_file()
    assert (home / ".operad-studio-install").is_file()
    assert _uninstall(tmp_path, home) == 0


def test_uninstall_rejects_linked_data_before_removing_runtime(tmp_path) -> None:
    home, launcher = _fake_install(tmp_path)
    backups = home / "backups"
    backups.mkdir()
    backup = backups / "keep.bak.zip"
    backup.touch()
    (home / "data").rmdir()
    try:
        (home / "data").symlink_to(backups, target_is_directory=True)
    except OSError:
        pytest.skip("Creating directory symlinks is unavailable.")

    assert _uninstall(tmp_path, home, data=True) == 1
    assert backup.is_file()
    assert (home / "app").is_dir()
    assert launcher.is_file()


def test_uninstall_rejects_root_alias(tmp_path) -> None:
    assert _uninstall(tmp_path, Path(Path.home().anchor) / "nonexistent" / "..", data=True) == 1


def test_recursive_removal_rejects_parent_traversal(tmp_path) -> None:
    managed = tmp_path / "managed"
    managed.mkdir()
    sibling = tmp_path / "keep"
    sibling.touch()

    with pytest.raises(InstallError, match="Refusing to remove"):
        remove_tree(managed / "..", managed)
    assert sibling.is_file()


def test_uninstall_does_not_delete_unrelated_launcher(tmp_path) -> None:
    home, launcher = _fake_install(tmp_path)
    launcher.write_text(
        f"# mentions {home} but belongs to another installation\n", encoding="utf-8"
    )

    assert _uninstall(tmp_path, home) == 0
    assert launcher.is_file()
