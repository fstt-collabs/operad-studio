"""Anonymous access to public GitHub release metadata and assets."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from operad_studio import __version__
from operad_studio.paths import find_repo_root, get_paths

_DEFAULT_REPO = "fstt-collabs/operad-studio"
_SEMVER = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


class ReleaseError(RuntimeError):
    """An update could not be checked or installed."""


@dataclass(frozen=True)
class Release:
    repo: str
    tag: str
    notes: str

    @property
    def version(self) -> str:
        return self.tag.removeprefix("v")

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/releases/tag/{self.tag}"


def release_install() -> dict[str, str] | None:
    """Recognize the managed install for this app home, not an editable checkout."""
    home = get_paths().home
    if find_repo_root() is not None or not Path(__file__).resolve().is_relative_to(
        (home / "app" / "venv").resolve()
    ):
        return None
    marker = read_install_marker(home)
    return marker if marker.get("mode", "").strip() == "release" else None


def read_install_marker(home: Path) -> dict[str, str]:
    try:
        lines = (home / ".operad-studio-install").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return {}
    return dict(line.split("=", 1) for line in lines if "=" in line)


def installed_launcher(home: Path, recorded_bin: str | None = None) -> Path | None:
    override = os.environ.get("OPERAD_BIN_DIR", "").strip() or recorded_bin
    if override:
        bin_dir = Path(override).expanduser().resolve()
    elif os.name == "nt":
        bin_dir = home / "bin"
    else:
        bin_dir = Path.home() / ".local" / "bin"

    names = ("operad.cmd", "operad") if os.name == "nt" else ("operad",)
    for name in names:
        candidate = bin_dir / name
        if not candidate.is_file():
            continue
        try:
            content = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if str(home) in content:
            return candidate
    return None


def _release_response(repo: str, endpoint: str) -> bytes | None:
    request = Request(
        f"https://api.github.com/repos/{repo}/releases/{endpoint}",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Operad-Studio"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            return response.read()
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise ReleaseError(f"GitHub returned HTTP {exc.code} while checking for updates.") from exc
    except (OSError, HTTPException) as exc:
        raise ReleaseError("Could not reach GitHub to check for updates.") from exc


def available_release(recorded_repo: str | None = None) -> Release | None:
    repo = os.environ.get("OPERAD_STUDIO_REPO") or recorded_repo or _DEFAULT_REPO
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+", repo) or repo.split("/")[1] in {
        ".",
        "..",
    }:
        raise ReleaseError("OPERAD_STUDIO_REPO must be a GitHub owner/repository.")
    installed = __version__
    installed_base = installed.removesuffix("-dev")
    installed_is_stable = installed_base == installed
    if not re.fullmatch(_SEMVER, installed_base):
        raise ReleaseError("The installed version is not a supported release version.")

    response = _release_response(repo, "latest")
    if response is None:
        # GitHub's latest endpoint excludes prereleases, including our preview.
        if not installed_is_stable and _release_response(repo, f"tags/v{installed}") is not None:
            return None
        raise ReleaseError(f"No public GitHub release is available for {repo}.")

    try:
        metadata = json.loads(response)
        if metadata["draft"] or metadata["prerelease"]:
            return None
        tag = metadata["tag_name"]
        if not isinstance(tag, str) or not re.fullmatch(f"v{_SEMVER}", tag):
            raise ValueError
        installed_version = (tuple(map(int, installed_base.split("."))), installed_is_stable)
        latest_version = (tuple(map(int, tag[1:].split("."))), True)
        if latest_version <= installed_version:
            return None
        notes = metadata["body"] or ""
        if not isinstance(notes, str):
            raise ValueError
        names = {asset["name"] for asset in metadata["assets"]}
        if not set(_asset_names(tag[1:])).issubset(names):
            raise ReleaseError(f"Release {tag} is missing update assets.")
    except (KeyError, TypeError, ValueError) as exc:
        raise ReleaseError("GitHub returned invalid release metadata.") from exc
    return Release(repo, tag, notes)


def _asset_names(version: str) -> tuple[str, str, str]:
    installer = "install.ps1" if os.name == "nt" else "install.sh"
    return installer, f"operad_studio-{version}-py3-none-any.whl", "SHA256SUMS"


def download_update(release: Release, destination: Path) -> tuple[Path, Path]:
    installer, wheel, sums = _asset_names(release.version)
    base_url = f"https://github.com/{release.repo}/releases/download/{release.tag}"
    for name in (installer, wheel, sums):
        try:
            with (
                urlopen(f"{base_url}/{name}", timeout=30) as response,
                (destination / name).open("wb") as stream,
            ):
                shutil.copyfileobj(response, stream)
        except (OSError, HTTPException) as exc:
            raise ReleaseError(f"Could not download {name} for release {release.tag}.") from exc
    checksums = {}
    for line in (destination / sums).read_text(encoding="utf-8", errors="replace").splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) == 2:
            checksums[fields[1].removeprefix("*")] = fields[0].lower()
    for name in (installer, wheel):
        with (destination / name).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != checksums.get(name):
            raise ReleaseError(f"Checksum verification failed for {name}.")
    return destination / installer, destination / wheel
