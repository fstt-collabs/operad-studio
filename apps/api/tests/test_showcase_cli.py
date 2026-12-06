"""Verify showcase serving keeps its isolated home reserved."""

from __future__ import annotations

import os
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from scripts import seed_showcase
from scripts.showcase.home import ShowcaseError, showcase_home


def test_cli_keeps_the_home_locked_while_serving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "seed"
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(seed_showcase, "_seed", lambda: None)

    def serve(command: list[str], *, cwd: Path, check: bool) -> CompletedProcess[str]:
        assert (cwd / "scripts" / "dev.py").is_file()
        assert check is False
        assert command[1:] == ["scripts/dev.py", "dev"]
        assert os.environ["OPERAD_STUDIO_HOME"] == str(target)
        assert os.environ["OPERAD_STUDIO_SHOW_TEST_BLOCKS"] == "true"
        with pytest.raises(ShowcaseError, match="already in use"), showcase_home(target):
            pytest.fail("A second invocation acquired the serving home")
        return CompletedProcess(command, 4)

    monkeypatch.setattr(seed_showcase.subprocess, "run", serve)
    assert (
        seed_showcase.main(
            [
                "--home",
                str(target),
                "--serve",
                "--show-test-blocks",
            ]
        )
        == 4
    )
    with showcase_home(target):
        pass
