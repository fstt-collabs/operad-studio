import argparse
import hashlib
import json
import sys
from http.client import HTTPMessage
from io import BytesIO, StringIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from operad_studio import releases
from operad_studio.cli import update


@pytest.mark.parametrize(
    ("installed", "tag", "prerelease", "expected"),
    [
        ("1.9.0", "v1.10.0", False, "1.10.0"),
        ("1.9.0", "v1.9.0", False, None),
        ("1.9.0", "v1.8.9", False, None),
        ("1.9.0", "v2.0.0-rc.1", True, None),
        ("0.0.0-dev", "v0.0.0", False, "0.0.0"),
    ],
)
def test_stable_updates_compare_version_components(
    monkeypatch: pytest.MonkeyPatch,
    installed: str,
    tag: str,
    prerelease: bool,
    expected: str | None,
) -> None:
    monkeypatch.setattr(releases, "__version__", installed)
    installer = releases._asset_names(tag[1:])[0]
    response = json.dumps(
        {
            "tag_name": tag,
            "body": "Release notes",
            "draft": False,
            "prerelease": prerelease,
            "assets": [
                {"name": installer},
                {"name": f"operad_studio-{tag[1:]}-py3-none-any.whl"},
                {"name": "SHA256SUMS"},
            ],
        }
    ).encode()
    monkeypatch.setattr(releases, "urlopen", lambda *args, **kwargs: BytesIO(response))
    release = releases.available_release()
    if expected is None:
        assert release is None
    else:
        assert release is not None
        assert release.version == expected
        assert release.notes == "Release notes"


def test_private_release_check_fails_without_using_github_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GH_TOKEN", "unused-test-token")
    monkeypatch.delenv("OPERAD_STUDIO_REPO", raising=False)
    monkeypatch.setattr(releases, "__version__", "1.9.0")

    def private_release(request: Request, *, timeout: int) -> BytesIO:
        url = "https://api.github.com/repos/owner/private-repo/releases/latest"
        assert request.full_url == url
        assert not request.has_header("Authorization")
        raise HTTPError(url, 404, "Not Found", HTTPMessage(), None)

    monkeypatch.setattr(releases, "urlopen", private_release)
    with pytest.raises(releases.ReleaseError, match="No public GitHub release is available"):
        releases.available_release("owner/private-repo")


def test_current_public_preview_when_there_is_no_stable_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(releases, "__version__", "0.0.0-dev")
    monkeypatch.setattr(
        releases,
        "_release_response",
        lambda repo, endpoint: b"{}" if endpoint == "tags/v0.0.0-dev" else None,
    )
    assert releases.available_release() is None


@pytest.mark.parametrize("corrupt", ["installer", "wheel"])
def test_update_rejects_tampered_assets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, corrupt: str
) -> None:
    release = releases.Release("owner/repo", "v1.2.0", "")
    installer, wheel, sums = releases._asset_names(release.version)
    digest = hashlib.sha256(b"original").hexdigest()
    assets = {
        sums: f"{digest}  {installer}\n{digest}  {wheel}\n".encode(),
        installer: b"changed" if corrupt == "installer" else b"original",
        wheel: b"changed" if corrupt == "wheel" else b"original",
    }
    base = "https://github.com/owner/repo/releases/download/v1.2.0/"

    def download_asset(url: str, *, timeout: int) -> BytesIO:
        assert url.startswith(base)
        return BytesIO(assets[url.removeprefix(base)])

    monkeypatch.setattr(releases, "urlopen", download_asset)

    with pytest.raises(releases.ReleaseError, match="Checksum verification failed"):
        releases.download_update(release, tmp_path)


@pytest.mark.parametrize(
    ("choice", "expected"),
    [("", []), ("1", ["backup", "install"]), ("2", ["install"])],
)
def test_interactive_update_selects_backup_or_cancel(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, choice: str, expected: list[str]
) -> None:
    class Terminal(StringIO):
        def isatty(self) -> bool:
            return True

    calls: list[str] = []
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    monkeypatch.delenv("OPERAD_STUDIO_NONINTERACTIVE", raising=False)
    monkeypatch.setattr(sys, "prefix", sys.base_prefix)
    monkeypatch.setattr(sys, "stdin", Terminal(choice + "\n"))
    monkeypatch.setattr(sys, "stderr", Terminal())
    (tmp_path / "app").mkdir()
    marker = {"version": update.__version__, "bin": str(tmp_path / "bin")}
    monkeypatch.setattr(update, "release_install", lambda: marker)
    monkeypatch.setattr(
        update, "available_release", lambda _repo: releases.Release("owner/repo", "v1.2.0", "")
    )
    monkeypatch.setattr(
        update, "download_update", lambda _release, dest: (dest / "installer", dest / "wheel")
    )

    def save_backup(_paths: object) -> Path:
        calls.append("backup")
        return tmp_path / "data.bak.zip"

    monkeypatch.setattr("operad_studio.backup.backup_data", save_backup)

    def install(command: list[str], *, check: bool, env: dict[str, str]) -> None:
        assert check
        assert env["OPERAD_STUDIO_NONINTERACTIVE"] == "1"
        assert "--reset" not in command and "-Reset" not in command
        calls.append("install")

    monkeypatch.setattr(update.subprocess, "run", install)
    assert update.update(argparse.Namespace(check=False, backup=False, yes=False)) == 0
    assert calls == expected
