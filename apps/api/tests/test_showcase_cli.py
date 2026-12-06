"""Parse showcase launch options and verify lock ownership when serving."""

from __future__ import annotations

import os
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from scripts import seed_showcase
from scripts.showcase.home import ShowcaseError, showcase_home


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--api-port", "wrong"),
        ("--api-port", "0"),
        ("--web-port", "65536"),
        ("--web-port", "-1"),
    ],
)
def test_reject_invalid_port_before_creating_the_home(
    flag: str, value: str, tmp_path: Path
) -> None:
    target = tmp_path / "seed"
    with pytest.raises(SystemExit) as error:
        seed_showcase.main(["--home", str(target), "--serve", flag, value])
    assert error.value.code == 2
    assert not target.exists()


def test_port_argument_requires_serving(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    with pytest.raises(SystemExit) as error:
        seed_showcase.main(["--home", str(target), "--api-port", "9000"])
    assert error.value.code == 2
    assert not target.exists()


def test_cli_forwards_options_and_keeps_the_home_locked_while_serving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "seed"
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(seed_showcase, "_seed", lambda: None)

    def serve(command: list[str], *, cwd: Path, check: bool) -> CompletedProcess[str]:
        assert (cwd / "scripts" / "dev.py").is_file()
        assert check is False
        assert command[1:] == [
            "scripts/dev.py",
            "dev",
            "--api-port",
            "9001",
            "--web-port",
            "9002",
            "--host",
            "0.0.0.0",
        ]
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
                "--api-port",
                "9001",
                "--web-port",
                "9002",
                "--host",
                "0.0.0.0",
                "--show-test-blocks",
            ]
        )
        == 4
    )
    with showcase_home(target):
        pass
