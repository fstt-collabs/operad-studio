"""The seeder must take ownership before opening its SQLite database."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from scripts.showcase.home import ShowcaseError, configure_showcase, showcase_home

from operad_studio.paths import AppPaths, get_paths


def test_claim_reuses_a_previously_created_home(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    with showcase_home(target) as home:
        assert home == target
        (home / "keep.txt").write_text("keep", encoding="utf-8")
    with showcase_home(target) as home:
        assert (home / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_lock_prevents_a_second_showcase_command(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    with (
        showcase_home(target),
        pytest.raises(ShowcaseError, match="already in use"),
        showcase_home(target),
    ):
        pytest.fail("Overlapping commands acquired the same home")


def test_lock_is_released_when_seeding_raises(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    with pytest.raises(RuntimeError, match="induced error"), showcase_home(target):
        raise RuntimeError("induced error")
    with showcase_home(target) as home:
        assert home == target


def test_forged_marker_is_rejected(tmp_path: Path) -> None:
    marker = tmp_path / ".operad-showcase-owner"
    marker.write_bytes(b"not the showcase format")
    with pytest.raises(ShowcaseError, match="ownership marker is invalid"), showcase_home(tmp_path):
        pytest.fail("Invalid marker authorized writing")
    assert marker.read_bytes() == b"not the showcase format"


def test_configured_main_home_is_protected_even_when_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    with pytest.raises(ShowcaseError, match="outside your app home"), showcase_home(tmp_path):
        pytest.fail("The real application home was accepted")
    assert not list(tmp_path.iterdir())


def test_showcase_cannot_be_created_under_the_main_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    target = tmp_path / "nested" / "seed"
    with pytest.raises(ShowcaseError, match="outside your app home"), showcase_home(target):
        pytest.fail("A nested real-home directory was accepted")
    assert not target.exists()


def test_home_config_can_point_back_to_an_owned_showcase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with showcase_home(tmp_path):
        pass
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    with showcase_home(tmp_path) as home:
        assert home == tmp_path


def test_reject_link_to_external_home(tmp_path: Path) -> None:
    external = tmp_path / "external"
    external.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(external, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("This host cannot create directory symlinks")
    with pytest.raises(ShowcaseError, match="symbolic link"), showcase_home(link):
        pytest.fail("The symlink was accepted as a home")
    assert not list(external.iterdir())


def test_reject_nested_directory_link(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    outside = tmp_path / "outside"
    outside.mkdir()
    with showcase_home(target) as home:
        try:
            (home / "data").symlink_to(outside, target_is_directory=True)
        except (NotImplementedError, OSError):
            pytest.skip("This host cannot create directory symlinks")
    with pytest.raises(ShowcaseError, match="within the showcase home"), showcase_home(target):
        pytest.fail("An external data directory was accepted")
    assert not list(outside.iterdir())


def test_reject_hardlinked_files(tmp_path: Path) -> None:
    outside = tmp_path / "original.txt"
    outside.write_bytes(b"original")
    target = tmp_path / "seed"
    with showcase_home(target) as home:
        try:
            (home / "linked.txt").hardlink_to(outside)
        except (NotImplementedError, OSError):
            pytest.skip("This filesystem cannot create file hard links")
    with pytest.raises(ShowcaseError, match="hard links"), showcase_home(target):
        pytest.fail("An external hard link was accepted")
    assert outside.read_bytes() == b"original"


@pytest.mark.parametrize(
    "directory",
    [
        "data",
        "projects",
        "outputs",
        "config",
        "models",
        "cache",
        "logs",
        "tools",
    ],
)
def test_showcase_ignores_inherited_directory_override(
    directory: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setenv(f"OPERAD_STUDIO_{directory.upper()}_DIR", str(tmp_path / "outside"))
    target = tmp_path / "seed"
    configure_showcase(target)
    assert getattr(get_paths(), directory) == target / directory
    assert not (tmp_path / "outside").exists()


def test_showcase_clears_lowercase_database_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setenv("database_url", "sqlite:///private.db")
    configure_showcase(tmp_path)
    assert "database_url" not in os.environ
    assert os.environ["DATABASE_URL"] == get_paths().database_url


def test_database_url_cannot_resolve_to_another_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(AppPaths, "database_url", property(lambda _: "sqlite:///outside.db"))
    with pytest.raises(ShowcaseError, match="SQLite URL"):
        configure_showcase(tmp_path)


def test_database_url_cannot_enable_sqlite_uri_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(
        AppPaths,
        "database_url",
        property(lambda self: f"sqlite:///{self.db_file.as_posix()}?uri=true"),
    )
    with pytest.raises(ShowcaseError, match="SQLite URL"):
        configure_showcase(tmp_path)


def test_unparseable_database_url_has_a_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(os, "environ", dict(os.environ))
    monkeypatch.setattr(AppPaths, "database_url", property(lambda _: "unknown"))
    with pytest.raises(ShowcaseError, match="Cannot represent the showcase database path"):
        configure_showcase(tmp_path)
