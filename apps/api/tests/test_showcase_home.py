"""The seeder must take ownership before opening its SQLite database."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from operad_studio.paths import AppPaths, get_paths

from scripts.showcase.home import ShowcaseError, configure_showcase, showcase_home


def test_claim_reuses_a_previously_created_home(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    with showcase_home(target) as home:
        assert home == target
        (home / "keep.txt").write_text("keep", encoding="utf-8")
    with showcase_home(target) as home:
        assert (home / "keep.txt").read_text(encoding="utf-8") == "keep"
