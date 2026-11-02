from __future__ import annotations

import importlib
from unittest import mock

cli_main = importlib.import_module("operad_studio.cli.main")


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
