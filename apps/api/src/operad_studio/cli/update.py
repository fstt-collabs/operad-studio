"""Update an installer-managed release while the local app is stopped."""

from __future__ import annotations

import argparse
import errno
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from operad_studio import __version__
from operad_studio.paths import get_paths
from operad_studio.releases import (
    ReleaseError,
    available_release,
    download_update,
    installed_launcher,
    release_install,
)


@contextmanager
def release_app_lock(home: Path) -> Iterator[None]:
    # Keep the lock outside the environment the installer replaces.
    with (home / "app" / ".in-use").open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            raise ReleaseError("Stop Operad Studio and wait for any update to finish.") from exc
        yield


def update(args: argparse.Namespace) -> int:
    marker = release_install()
    if marker is None:
        raise ReleaseError("Update is only available for installer-managed releases.")
    release = available_release(marker.get("repo"))
    if release is None:
        print(f"Operad Studio {__version__} is up to date.")
        return 0
    print(f"Operad Studio {release.version} is available (installed: {__version__}).", flush=True)
    if args.check:
        if release.notes:
            print(f"\n{release.notes}")
        return 0
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        raise ReleaseError("Run `operad update` via the installed Windows launcher.")

    home = get_paths().home
    bin_path = marker.get("bin") or os.environ.get("OPERAD_BIN_DIR")
    if not bin_path:
        # Older Unix installers didn't record the launcher directory.
        launcher = installed_launcher(home)
        if launcher is None:
            raise ReleaseError(
                "Set OPERAD_BIN_DIR to the directory containing your operad launcher."
            )
        bin_path = str(launcher.parent)
    bin_dir = Path(bin_path).expanduser().resolve()
    with release_app_lock(home):
        if (release_install() or {}).get("version") != __version__:
            raise ReleaseError("The installed release changed. Run `operad update` again.")
        with TemporaryDirectory(prefix="operad-update-") as temporary:
            installer, wheel = download_update(release, Path(temporary))
            if os.name == "nt":
                powershell = (
                    Path(os.environ["SYSTEMROOT"])
                    / "System32/WindowsPowerShell/v1.0/powershell.exe"
                )
                command = [
                    str(powershell),
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(installer),
                    "-Release",
                    "-Version",
                    release.version,
                    "-Wheel",
                    str(wheel),
                    "-AppHome",
                    str(home),
                    "-BinDir",
                    str(bin_dir),
                    "-NoPath",
                ]
            else:
                command = [
                    "bash",
                    str(installer),
                    "--release",
                    "--version",
                    release.version,
                    "--wheel",
                    str(wheel),
                    "--home",
                    str(home),
                    "--bin-dir",
                    str(bin_dir),
                ]
            subprocess.run(
                command, check=True, env={**os.environ, "OPERAD_STUDIO_REPO": release.repo}
            )
    return 0
