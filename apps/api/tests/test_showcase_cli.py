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
