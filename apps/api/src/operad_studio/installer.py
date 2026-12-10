"""Standard-library installer, also embedded in the standalone release scripts."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
from contextlib import contextmanager, suppress
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir, mkdtemp, mkstemp
from urllib.error import HTTPError
from urllib.parse import unquote
from urllib.request import urlopen

PREVIEW = "0.0.0-dev"
VERSION_PATTERN = r"[0-9]+\.[0-9]+\.[0-9]+(?:-dev)?"
RUNTIME_DIRS = ("app", "tools", "cache")
DATA_DIRS = ("data", "projects", "models", "outputs", "logs", "config")
MARKER = ".operad-studio-install"
WORKER = "operad-uninstall.py"
WINDOWS = os.name == "nt"
PYTHON_INSTALL_FAILED = 4


class InstallError(RuntimeError):
    pass


class PythonInstallError(InstallError):
    pass


def linked(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def directory(value: str | Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute() or ".." in path.parts or linked(path):
        raise InstallError(f"Expected an absolute, non-linked directory: {path}")
    path = path.resolve()
    if path == Path(path.anchor) or Path.home().resolve().is_relative_to(path):
        raise InstallError(f"Refusing to use a filesystem root or user home: {path}")
    if any(char in str(path) for char in "\r\n"):
        raise InstallError(f"Invalid directory name: {path!r}")
    return path


def plain_dir(path: Path) -> None:
    if linked(path) or (path.exists() and (not path.is_dir() or path.is_mount())):
        raise InstallError(f"Expected a regular directory: {path}")


def plain_file(path: Path) -> None:
    if linked(path) or (path.exists() and not path.is_file()):
        raise InstallError(f"Expected a regular file: {path}")


def remove_tree(path: Path, parent: Path) -> None:
    """Only recurse into a checked directory directly below a checked parent."""
    if path.name in {"", ".", ".."} or path.parent != parent or directory(parent) != parent:
        raise InstallError(f"Refusing to remove {path} outside {parent}")
    check_tree(path)
    if path.exists():
        shutil.rmtree(path, onexc=_retry_readonly)


def check_tree(path: Path) -> None:
    plain_dir(path)
    if not path.exists():
        return
    if sys.platform == "linux":
        # is_mount() cannot detect same-device bind mounts on Linux.
        for line in Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines():
            target = re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), line.split()[4])
            if Path(target).is_relative_to(path):
                raise InstallError(f"Refusing to cross a mount in {path}: {target}")
    device = path.stat().st_dev
    for root, dirs, _ in os.walk(path, onerror=_raise):
        for name in dirs[:]:
            child = Path(root) / name
            if linked(child):
                if not (child.is_symlink() or child.is_junction()):
                    raise InstallError(f"Unexpected reparse point: {child}")
                dirs.remove(name)
            elif child.is_mount() or child.stat().st_dev != device:
                raise InstallError(f"Refusing to cross a mount in {path}: {child}")


def _raise(error: OSError) -> None:
    raise error


def _retry_readonly(func, name: str, error: BaseException) -> None:
    path = Path(name)
    if not WINDOWS or not isinstance(error, PermissionError) or linked(path):
        raise error
    info = path.stat()
    if info.st_mode & stat.S_IWRITE or info.st_nlink != 1:
        raise error
    path.chmod(stat.S_IWRITE)
    func(name)


def atomic_text(path: Path, text: str, mode: int = 0o644) -> None:
    fd, filename = mkstemp(dir=path.parent)
    staged = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        staged.chmod(mode)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


@contextmanager
def operation_lock(home: Path):
    # Keep one stable lock outside the app home so Windows can delete the
    # installation while it is held. Never unlink a lock other callers can open.
    user = str(os.getuid()) if hasattr(os, "getuid") else os.path.normcase(str(Path.home()))
    key = hashlib.sha256(f"{user}:{os.path.normcase(str(home))}".encode()).hexdigest()
    path = Path(gettempdir()) / f"operad-studio-{key}.lock"
    with file_lock(path):
        yield


@contextmanager
def file_lock(path: Path):
    plain_file(path)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise InstallError(
                "Stop Operad Studio and wait for any install or uninstall to finish."
            ) from exc
        yield


def check_legacy_app_stopped(home: Path) -> None:
    for name in (".in-use", ".install-lock"):
        lock = home / "app" / name
        if lock.exists() or linked(lock):
            plain_dir(lock.parent)
            with file_lock(lock):
                pass


def default_home() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "operad-studio"


def installation(home: Path) -> dict[str, str]:
    marker = home / MARKER
    plain_file(marker)
    if not marker.exists():
        return {}
    fields = {}
    for line in marker.read_text(encoding="utf-8-sig").splitlines():
        key, _, value = line.partition("=")
        if key in fields:
            raise InstallError(f"Invalid install marker: {marker}")
        fields[key] = value
    if fields.get("mode") not in {"source", "release"} or fields.get("home", str(home)) != str(
        home
    ):
        raise InstallError(f"Invalid install marker: {marker}")
    return fields


def launcher_signature(home: Path) -> str:
    digest = hashlib.sha256(os.path.normcase(str(home)).encode()).hexdigest()
    return f"Operad Studio launcher {digest}"


def owns_launcher(path: Path, home: Path) -> bool:
    if linked(path) or not path.is_file() or path.stat().st_size > 64 * 1024:
        return False
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    signature = launcher_signature(home)
    if f"# {signature}" in lines or f"rem {signature}" in lines:
        return True
    # Launchers written before the shared installer did not have a signature.
    return any(
        line in lines
        for line in (
            f'export OPERAD_STUDIO_HOME="${{OPERAD_STUDIO_HOME:-{home}}}"',
            f'export OPERAD_STUDIO_HOME="${{OPERAD_STUDIO_HOME:-{home.as_posix()}}}"',
            f'if not defined OPERAD_STUDIO_HOME set "OPERAD_STUDIO_HOME={home}"',
        )
    )


def user_path(bin_dir: Path, *, remove: bool = False) -> bool:
    if os.name != "nt":
        return False
    import ctypes
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        entries = value.split(";") if value else []
        matching = [
            entry for entry in entries if os.path.normcase(entry) == os.path.normcase(str(bin_dir))
        ]
        if remove and matching:
            entries = [entry for entry in entries if entry not in matching]
        elif not remove and not matching:
            entries.append(str(bin_dir))
        else:
            return False
        winreg.SetValueEx(key, "Path", 0, kind, ";".join(entries))
    # Let Explorer and newly opened terminals pick up the registry change.
    ctypes.windll.user32.SendMessageTimeoutW(
        0xFFFF, 0x001A, 0, ctypes.c_wchar_p("Environment"), 2, 200, None
    )
    return True


def check_custom_data(home: Path, targets: list[Path]) -> None:
    for name in DATA_DIRS:
        override = os.environ.get(f"OPERAD_STUDIO_{name.upper()}_DIR")
        if not override:
            continue
        path = Path(override).expanduser().resolve()
        if path != home / name and any(path.is_relative_to(target) for target in targets):
            raise InstallError(
                f"The selected directories include custom {name} storage: {override}"
            )


def uninstall(args, *, release_only: bool = False) -> int:
    home = directory(args.home or os.environ.get("OPERAD_STUDIO_HOME") or default_home())
    with operation_lock(home):
        marker = installation(home)
        if not marker or (release_only and marker["mode"] != "release"):
            raise InstallError(
                f"No {'release ' if release_only else ''}install marker at {home / MARKER}"
            )
        bin_dir = directory(
            args.bin_dir
            or os.environ.get("OPERAD_BIN_DIR")
            or marker.get("bin")
            or (home / "bin" if WINDOWS else Path.home() / ".local/bin")
        )
        launchers = [
            bin_dir / name
            for name in ("operad", "operad.cmd")
            if owns_launcher(bin_dir / name, home)
        ]
        worker = bin_dir / WORKER
        if marker.get("bin") == str(bin_dir) and owns_launcher(worker, home):
            launchers.append(worker)
        legacy_worker = bin_dir / "operad-uninstall.ps1"
        if (
            WINDOWS
            and marker.get("bin") == str(bin_dir)
            and not linked(legacy_worker)
            and legacy_worker.is_file()
            and legacy_worker.stat().st_size < 64 * 1024
        ):
            legacy = legacy_worker.read_text(encoding="utf-8-sig")
            legacy_home = str(home).replace("'", "''")
            if legacy.startswith(f"$appHome = '{legacy_home}'\n") and (
                "function Remove-InstallPath" in legacy and "OPERAD_UNINSTALL_STAGE" in legacy
            ):
                launchers.append(legacy_worker)
        names = ()
        if marker["mode"] == "release":
            names = RUNTIME_DIRS + (DATA_DIRS if args.data else ())
            if WINDOWS and Path(sys.executable).resolve().is_relative_to(home):
                raise InstallError("Run uninstall via the installed operad.cmd launcher.")
        targets = [home / name for name in names]
        check_custom_data(home, targets)
        for target in targets:
            check_tree(target)
        print(f"Removing Operad Studio from {home}")
        for target in targets + launchers:
            print(f"  {target}")
        if not args.data or marker["mode"] == "source":
            print("Local data and backups will be kept.")
        if getattr(args, "dry_run", False):
            return 0
        if not args.yes and (
            not sys.stdin.isatty()
            or input("Remove these paths? [y/N] ").strip().lower() not in {"y", "yes"}
        ):
            raise InstallError("Removal cancelled. Pass --yes to confirm non-interactively.")
        check_legacy_app_stopped(home)
        if WINDOWS and marker["mode"] == "release":
            python = python_in(home / "app/venv")
            if python.is_file():
                # Detect a locked runtime before removing site-packages or the launcher.
                with python.open("rb"):
                    pass
        for target in targets:
            remove_tree(target, home)
        if WINDOWS and marker.get("user-path") == str(bin_dir):
            user_path(bin_dir, remove=True)
        for launcher in launchers:
            launcher.unlink()
        (home / MARKER).unlink()
        for path in (bin_dir, home):
            if path.is_relative_to(home):
                with suppress(OSError):
                    path.rmdir()
    print("Operad Studio uninstalled.")
    return 0


def download(url: str, path: Path) -> None:
    with urlopen(url, timeout=60) as response, path.open("wb") as output:
        shutil.copyfileobj(response, output)


def release_wheel(args, work: Path) -> tuple[str, Path]:
    repo = os.environ.get("OPERAD_STUDIO_REPO") or "fstt-collabs/operad-studio"
    if not re.fullmatch(r"[\w-]+/[\w.-]+", repo, re.ASCII) or repo.endswith(("/.", "/..")):
        raise InstallError("OPERAD_STUDIO_REPO must be a GitHub owner/repository.")
    base = f"https://github.com/{repo}/releases"
    version = args.version
    local_wheel = Path(args.wheel).expanduser().resolve() if args.wheel else None
    if local_wheel is not None:
        if not local_wheel.is_file():
            raise InstallError(f"wheel not found: {local_wheel}")
        if not version:
            match = re.fullmatch(r"operad_studio-(.+)-py3-none-any\.whl", local_wheel.name)
            if not match:
                raise InstallError(
                    f"Could not infer the version from {local_wheel}; pass --version."
                )
            wheel_version = match[1]
            version = (
                wheel_version.removesuffix(".dev0") + "-dev"
                if wheel_version.endswith(".dev0")
                else wheel_version
            )
    if not version:
        label = work / "version.txt"
        try:
            download(f"{base}/latest/download/version.txt", label)
        except HTTPError as exc:
            if exc.code != 404:
                raise
            download(f"{base}/download/v{PREVIEW}/version.txt", label)
        version = label.read_text(encoding="utf-8").strip()
    version = version.removeprefix("v")
    if not re.fullmatch(VERSION_PATTERN, version):
        raise InstallError(f"Invalid release version: {version!r}")
    if local_wheel is not None:
        return version, local_wheel
    wheel_version = version.removesuffix("-dev") + ".dev0" if version.endswith("-dev") else version
    name = f"operad_studio-{wheel_version}-py3-none-any.whl"
    wheel = work / name
    url = f"{base}/download/v{version}"
    print(f"Downloading {name}", flush=True)
    download(os.environ.get("OPERAD_STUDIO_WHEEL_URL") or f"{url}/{name}", wheel)
    if not args.skip_checksum:
        sums = work / "SHA256SUMS"
        download(f"{url}/SHA256SUMS", sums)
        entries = [line.split(maxsplit=1) for line in sums.read_text(encoding="utf-8").splitlines()]
        checksums = {
            entry[1].removeprefix("*"): entry[0].lower() for entry in entries if len(entry) == 2
        }
        with wheel.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if checksums.get(name) != digest:
            raise InstallError(f"Checksum verification failed for {name}.")
    return version, wheel


def python_in(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if WINDOWS else "bin/python")


def migrate(venv: Path, env: dict[str, str], reset: bool, backup: bool) -> int:
    command = [str(python_in(venv)), "-m", "operad_studio.migrations"]
    if reset:
        command.append("--reset-data")
    if backup:
        command.append("--backup")
    return subprocess.run(command, env=env, stdout=subprocess.DEVNULL).returncode


def terminal_choice(prompt: str) -> str:
    try:
        with (
            open("CONIN$" if WINDOWS else "/dev/tty", encoding="utf-8") as terminal,
            open("CONOUT$" if WINDOWS else "/dev/tty", "w", encoding="utf-8") as output,
        ):
            print(prompt, end="", file=output, flush=True)
            return terminal.readline().strip()
    except OSError:
        return ""


def reset_choice(args, status: int, home: Path) -> str:
    if status != 3 or args.reset or args.non_interactive:
        return ""
    return terminal_choice(
        f'\nReset and reinstall Operad Studio in "{home}"?\n'
        "A reset deletes local projects, datasets, models and outputs.\n"
        "  1) Create a backup ZIP, then reset and reinstall\n"
        "  2) Reset and reinstall without a backup\n"
        "  Enter) Keep data and stop\nChoose [1/2/Enter]: "
    )


def runtime_is_broken(home: Path, marker: dict[str, str], *, source: bool) -> bool:
    for path in (home / "tools/python", home / "cache/uv"):
        if linked(path) or (path.exists() and not path.is_dir()):
            return True
    if source:
        return False
    environments = [home / "app" / name for name in ("venv", "venv.previous")]
    found = [path for path in environments if path.exists() or linked(path)]
    return any(
        linked(path) or not (path / "pyvenv.cfg").is_file() or not python_in(path).is_file()
        for path in found
    ) or (bool(marker.get("version")) and not found)


def choose_runtime_repair(args, home: Path, targets: list[Path]) -> str:
    if args.repair:
        return "1"
    paths = "".join(f"  {path}\n" for path in targets)
    if not args.non_interactive:
        choice = terminal_choice(
            f"\nOperad Studio found an incomplete or damaged installation:\n{paths}"
            "  1) Replace the runtime and keep the old files aside\n"
            "  2) Replace the runtime and remove the old files after installation succeeds\n"
            "  Enter) Leave the existing installation alone and stop\n"
            "Projects, data, models, outputs and backups are kept.\n"
            "Choose [1/2/Enter]: "
        )
        if choice in {"1", "2"}:
            return choice
    raise InstallError(
        f"Runtime repair required at {home}. No runtime files were changed. "
        "Use --repair (Bash) or -Repair (PowerShell) to replace the runtime "
        "and keep the old files aside."
    )


def check_runtime_data(home: Path, targets: list[Path]) -> None:
    check_custom_data(home, targets)
    database_url = os.environ.get("DATABASE_URL", "")
    sqlite = re.fullmatch(r"sqlite(?:\+[^:/]+)?:///(.*?)(?:\?.*)?", database_url)
    if sqlite and sqlite[1]:
        database = Path(unquote(sqlite[1]).removeprefix("file:")).expanduser().resolve()
        if any(database.is_relative_to(target) for target in targets):
            raise InstallError(f"The selected directories include a custom database: {database}")


def stage_runtime(home: Path, targets: list[Path]) -> Path:
    check_runtime_data(home, targets)
    for target in targets:
        check_tree(target)
    check_legacy_app_stopped(home)
    staging = Path(mkdtemp(prefix=".operad-runtime-before-repair-", dir=home))
    print(f"Saving the previous runtime in {staging}", flush=True)
    moved = []
    try:
        for target in targets:
            target.rename(staging / target.name)
            moved.append(target)
    except OSError:
        for target in reversed(moved):
            (staging / target.name).rename(target)
        staging.rmdir()
        raise
    return staging


def web_build(web: Path, work: Path) -> None:
    url = os.environ.get("OPERAD_STUDIO_WEB_DIST_URL")
    if url:
        archive = work / "web.tar.gz"
        download(url, archive)
        with tarfile.open(archive) as bundle:
            for member in bundle.getmembers():
                _, _, name = member.name.partition("/")
                if not name:
                    continue
                if not (member.isfile() or member.isdir()):
                    raise InstallError(f"Unexpected entry in web archive: {member.name}")
                member.name = name
                bundle.extract(member, web / "dist", filter="data")
        return
    npm = shutil.which("npm.cmd" if WINDOWS else "npm")
    if not npm:
        raise InstallError(
            "Install Node.js/npm or set OPERAD_STUDIO_WEB_DIST_URL to build the web UI."
        )
    for flags in (["ci", "--include=dev"], ["run", "build"]):
        subprocess.run([npm, *flags], cwd=web, check=True)


@contextmanager
def replace_venv(venv: Path, previous: Path):
    if venv.exists():
        if not (venv / "pyvenv.cfg").is_file():
            raise InstallError(
                f"Refusing to replace a directory that is not a virtual environment: {venv}"
            )
        venv.rename(previous)
    try:
        yield
    except BaseException:
        remove_tree(venv, venv.parent)
        if previous.exists():
            previous.rename(venv)
        raise
    else:
        remove_tree(previous, venv.parent)


def recover_venv(venv: Path, previous: Path) -> None:
    plain_dir(venv)
    plain_dir(previous)
    if venv.exists() and not (venv / "pyvenv.cfg").is_file():
        raise InstallError(f"Not a virtual environment: {venv}")
    if previous.exists():
        if not (previous / "pyvenv.cfg").is_file():
            raise InstallError(f"Unexpected environment backup: {previous}")
        if not venv.exists():
            previous.rename(venv)
        else:
            remove_tree(previous, venv.parent)


def source_install(args, uv: Path, root: Path, env: dict[str, str], work: Path) -> Path:
    api, web = root / "apps/api", root / "apps/web"
    for path in (root / "apps", api, web, web / "dist", web / "node_modules"):
        plain_dir(path)
    venv = api / ".venv"
    previous = api / ".venv.operad-previous"
    env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    with operation_lock(api):
        recover_venv(venv, previous)

        def setup(reset: bool, backup: bool) -> int:
            check_tree(venv)
            subprocess.run([uv, "sync", "--frozen"], cwd=api, env=env, check=True)
            if not args.skip_web and (
                args.force or reset or not (web / "dist/index.html").is_file()
            ):
                check_tree(web / "dist")
                check_tree(web / "node_modules")
                web_build(web, work)
            return 0 if args.skip_migrate else migrate(venv, env, reset, backup)

        status = 0 if args.reset else setup(False, False)
        choice = reset_choice(args, status, Path(env["OPERAD_STUDIO_HOME"]))
        if args.reset or choice in {"1", "2"}:
            with replace_venv(venv, previous):
                if setup(True, args.backup or choice == "1"):
                    raise InstallError("database migration failed")
        elif status:
            raise InstallError("database migration failed")
    return python_in(venv)


def release_install(
    args, uv: Path, home: Path, env: dict[str, str], version: str, wheel: Path
) -> Path:
    app = home / "app"
    app.mkdir(exist_ok=True)
    venv, previous = app / "venv", app / "venv.previous"
    recover_venv(venv, previous)
    for abandoned in app.glob("venv.new.*"):
        if re.fullmatch(r"venv\.new\.[A-Za-z0-9_]{6,8}", abandoned.name) and not linked(abandoned):
            remove_tree(abandoned, app)
    fresh = Path(mkdtemp(prefix="venv.new.", dir=app))
    try:
        version_spec = os.environ.get("OPERAD_STUDIO_PYTHON") or "3.14"
        result = subprocess.run(
            [uv, "python", "install", "--no-bin", "--no-registry", version_spec],
            env=env,
        )
        if result.returncode:
            raise PythonInstallError(f"Could not install Python {version_spec}.")
        subprocess.run(
            [
                uv,
                "venv",
                "--python",
                version_spec,
                "--managed-python",
                "--allow-existing",
                fresh.name,
            ],
            cwd=app,
            env=env,
            check=True,
        )
        subprocess.run(
            [uv, "pip", "install", "--python", python_in(fresh), "--torch-backend", "cpu", wheel],
            env=env,
            check=True,
        )
        subprocess.run([python_in(fresh), "-I", "-c", "import operad_studio"], check=True)
        with replace_venv(venv, previous):
            fresh.rename(venv)
            if not args.skip_migrate:
                status = migrate(venv, env, args.reset, args.backup)
                choice = reset_choice(args, status, home)
                if choice in {"1", "2"}:
                    status = migrate(venv, env, True, choice == "1")
                if status:
                    raise InstallError("database migration failed")
    finally:
        remove_tree(fresh, app)
    atomic_text(app / "VERSION", version + "\n")
    return python_in(venv)


def write_launchers(bin_dir: Path, home: Path, python: Path, root: Path | None) -> None:
    signature = launcher_signature(home)
    shell = f"#!/usr/bin/env sh\n# {signature}\n"
    shell += (
        'if [ -z "${OPERAD_STUDIO_HOME-}" ]; then\n'
        f"  export OPERAD_STUDIO_HOME={shlex.quote(home.as_posix())}\nfi\n"
    )
    if root:
        shell += (
            'if [ -z "${OPERAD_STUDIO_ROOT-}" ]; then\n'
            f"  export OPERAD_STUDIO_ROOT={shlex.quote(root.as_posix())}\nfi\n"
        )
    if WINDOWS and not root:
        shell += 'case "${1-}" in uninstall|update) exec "$(dirname "$0")/operad.cmd" "$@";; esac\n'
    shell += f'exec {shlex.quote(python.as_posix())} -m operad_studio "$@"\n'
    atomic_text(bin_dir / "operad", shell, 0o755)
    if not WINDOWS:
        return
    cmd = ["@echo off", f"rem {signature}", "setlocal DisableDelayedExpansion"]
    home_cmd = str(home).replace("%", "%%")
    cmd.append(f'if not defined OPERAD_STUDIO_HOME set "OPERAD_STUDIO_HOME={home_cmd}"')
    python_cmd = str(python).replace("%", "%%")
    normal = [f'"{python_cmd}" -m operad_studio %*', "exit /b %ERRORLEVEL%"]
    if root:
        root_cmd = str(root).replace("%", "%%")
        cmd.append(f'if not defined OPERAD_STUDIO_ROOT set "OPERAD_STUDIO_ROOT={root_cmd}"')
        cmd.extend(normal)
    else:
        base = (
            subprocess.check_output(
                [python, "-I", "-X", "utf8", "-c", "import sys; print(sys._base_executable)"],
                encoding="utf-8",
            )
            .strip()
            .replace("%", "%%")
        )
        packages = str(python.parent.parent / "Lib/site-packages").replace("%", "%%")
        external = str(Path(sys.executable).resolve()).replace("%", "%%")
        worker = bin_dir / WORKER
        # An external interpreter can remove the entire bundled runtime.
        source = globals().get("INSTALLER_SOURCE")
        if source is None:
            source = Path(__file__).read_text(encoding="utf-8")
        atomic_text(worker, f"# {signature}\n# home={home}\n" + source)
        cmd.extend(
            [
                'if /i "%~1"=="uninstall" goto :uninstall',
                'if /i "%~1"=="update" (',
                f'  "{base}" -I -c "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); '
                f"runpy.run_module('operad_studio',run_name='__main__')\" \"{packages}\" %*",
                "  if errorlevel 1 exit /b 1",
                "  exit /b 0",
                ")",
            ]
        )
        cmd.extend(normal)
        cmd.extend(
            [
                ":uninstall",
                'set "OPERAD_STAGE=%TEMP%\\operad-uninstall-%RANDOM%-%RANDOM%-%RANDOM%.cmd"',
                f'"{external}" -I "%~dp0{WORKER}" --stage "%OPERAD_STAGE%"',
                "if errorlevel 1 exit /b 1",
                '"%OPERAD_STAGE%" %*',
            ]
        )
    atomic_text(bin_dir / "operad.cmd", "\r\n".join(cmd) + "\r\n")


def install(args) -> int:
    root = directory(args.checkout) if args.checkout and not args.release else None
    if args.source and root is None:
        raise InstallError("Source mode needs a checkout of Operad Studio.")
    if args.reset and args.skip_migrate:
        raise InstallError("--reset requires migrations to be enabled.")
    if args.backup and not args.reset:
        raise InstallError("--backup requires --reset.")
    home = directory(args.home or os.environ.get("OPERAD_STUDIO_HOME") or default_home())
    bin_dir = directory(
        args.bin_dir
        or os.environ.get("OPERAD_BIN_DIR")
        or (home / "bin" if WINDOWS else Path.home() / ".local/bin")
    )
    if any(bin_dir.is_relative_to(home / name) for name in (*RUNTIME_DIRS, *DATA_DIRS, "backups")):
        raise InstallError(
            "Keep the launcher directory outside managed runtime and data directories."
        )
    if WINDOWS and not root and Path(sys.executable).resolve().is_relative_to(home):
        raise InstallError("The bootstrap Python must be outside the release app home.")
    with operation_lock(home), TemporaryDirectory(prefix="operad-install-") as temp:
        marker = installation(home)
        discard = marker.get("repair-discard")
        if discard and not re.fullmatch(r"\.operad-runtime-before-repair-[a-z0-9_]{8}", discard):
            raise InstallError(f"Invalid runtime repair path in {home / MARKER}")
        updating_from = os.environ.get("OPERAD_STUDIO_UPDATING_FROM")
        if updating_from and (args.reset or marker.get("version") != updating_from):
            raise InstallError("The installation changed. Run `operad update` again.")
        for name in (*RUNTIME_DIRS, *DATA_DIRS):
            plain_dir(home / name)
        targets = [home / name for name in RUNTIME_DIRS if (home / name).exists()]
        repair = ""
        unmarked_runtime = not marker and any(any(path.iterdir()) for path in targets)
        requested_repair = args.repair and marker.get("repair-in-progress") != "1"
        if targets and (
            requested_repair
            or unmarked_runtime
            or runtime_is_broken(home, marker, source=root is not None)
        ):
            repair = choose_runtime_repair(args, home, targets)
        check_legacy_app_stopped(home)
        if not repair:
            for child in (home / "tools/python", home / "cache/uv"):
                plain_dir(child)
        for name in ("operad", "operad.cmd", WORKER) if WINDOWS else ("operad",):
            candidate = bin_dir / name
            if (candidate.exists() or linked(candidate)) and not owns_launcher(candidate, home):
                raise InstallError(f"Refusing to overwrite an unrelated launcher: {candidate}")
        work = Path(temp)
        release = None if root else release_wheel(args, work)
        uv = Path(args.uv).resolve()
        fields = {"home": str(home), "bin": str(bin_dir), "mode": "source" if root else "release"}
        if repair:
            if any(Path(sys.executable).resolve().is_relative_to(path) for path in targets):
                raise InstallError(
                    "Run the installer using Python outside the runtime being replaced."
                )
            if any(uv.is_relative_to(path) for path in targets):
                staged_uv = work / uv.name
                shutil.copy2(uv, staged_uv)
                uv = staged_uv
            staging = stage_runtime(home, targets)
            if repair == "2":
                discard = staging.name
            # A download retry must not move the runtime again or lose the
            # explicit choice to remove the previous files after success.
            marker = {**(marker or fields), "repair-in-progress": "1"}
            marker.pop("version", None)
            if discard:
                marker["repair-discard"] = discard
            atomic_text(home / MARKER, marker_text(marker))
        env = {
            **os.environ,
            "OPERAD_STUDIO_HOME": str(home),
            "UV_PYTHON_INSTALL_DIR": str(home / "tools/python"),
            "UV_CACHE_DIR": str(home / "cache/uv"),
        }
        for name in (*DATA_DIRS, "cache", "tools"):
            (home / name).mkdir(parents=True, exist_ok=True)
        bin_dir.mkdir(parents=True, exist_ok=True)
        if not marker:
            # Claim the layout before creating runtime files so a failed first
            # install can be retried without adopting unrelated directories.
            atomic_text(home / MARKER, marker_text(fields))
        if args.save_uv:
            local_uv = home / "tools" / ("uv.exe" if WINDOWS else "uv")
            plain_file(local_uv)
            if not local_uv.exists():
                shutil.copy2(uv, local_uv)
        if root:
            python = source_install(args, uv, root, env, work)
            summary = "source checkout"
        else:
            assert release is not None
            version, wheel = release
            python = release_install(args, uv, home, env, version, wheel)
            fields.update(
                version=version,
                repo=os.environ.get("OPERAD_STUDIO_REPO") or "fstt-collabs/operad-studio",
            )
            summary = f"release {version}"
        write_launchers(bin_dir, home, python, root)
        if WINDOWS and (
            (not args.no_path and user_path(bin_dir)) or marker.get("user-path") == str(bin_dir)
        ):
            fields["user-path"] = str(bin_dir)
        if discard:
            fields["repair-discard"] = discard
        atomic_text(home / MARKER, marker_text(fields))
        if discard:
            previous_runtime = home / discard
            try:
                check_runtime_data(home, [previous_runtime])
                remove_tree(previous_runtime, home)
            except (InstallError, OSError) as exc:
                print(
                    f"Could not remove the previous runtime at {previous_runtime}: {exc}",
                    file=sys.stderr,
                )
            else:
                fields.pop("repair-discard")
                atomic_text(home / MARKER, marker_text(fields))
    print(
        f"\nInstalled Operad Studio ({summary}).\n\n"
        f"  app data  {home}\n  command   {bin_dir / 'operad'}"
    )
    print("\nRun `operad start` to open Studio. If needed, add the command directory to PATH.")
    return 0


def marker_text(fields: dict[str, str]) -> str:
    return "".join(f"{key}={value}\n" for key, value in fields.items())


def windows_stage(stage: Path) -> int:
    # Transfer control away from the installed batch file before removing it.
    # cmd.exe still reads this temporary batch file when returning the status.
    # Schedule its removal after the batch exits.
    python = sys.executable.replace("%", "%%")
    worker = str(Path(__file__).resolve()).replace("%", "%%")
    cleanup = (
        "import sys,time; from pathlib import Path; "
        "time.sleep(2); Path(sys.argv[1]).unlink(missing_ok=True)"
    )
    spawn = (
        "import subprocess,sys; "
        f"subprocess.Popen([sys.executable,'-I','-c',{cleanup!r},sys.argv[1]], "
        "creationflags=subprocess.DETACHED_PROCESS, stdin=subprocess.DEVNULL, "
        "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)"
    )
    command = (
        "@echo off\r\nsetlocal DisableDelayedExpansion\r\n"
        f'"{python}" -I "{worker}" %*\r\n'
        'set "operad_status=%ERRORLEVEL%"\r\n'
        f'"{python}" -I -c "{spawn}" "%~f0"\r\n'
        "exit /b %operad_status%\r\n"
    )
    with stage.open("x", encoding="utf-8", newline="") as output:
        output.write(command)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if WINDOWS and len(argv) == 2 and argv[0] == "--stage":
            return windows_stage(Path(argv[1]))
        removing = bool(argv and argv[0] == "uninstall")
        parser = argparse.ArgumentParser(
            prog="operad uninstall" if removing else "Operad Studio installer"
        )
        parser.add_argument("--home")
        parser.add_argument("--bin-dir")
        if removing:
            for flag in ("data", "yes", "dry-run"):
                parser.add_argument(f"--{flag}", action="store_true")
            if WINDOWS and Path(__file__).name == WORKER:
                # The Windows launcher owns the worker; do not take the home or
                # launcher directory from environment overrides in this path.
                home = worker_home()
                args = parser.parse_args(argv[1:])
                if args.home or args.bin_dir:
                    raise InstallError("This launcher only uninstalls its own installation.")
                args.home, args.bin_dir = home, str(Path(__file__).parent)
                return uninstall(args, release_only=True)
            return uninstall(parser.parse_args(argv[1:]))
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--source", action="store_true")
        mode.add_argument("--release", action="store_true")
        parser.add_argument("--checkout", help=argparse.SUPPRESS)
        parser.add_argument("--uv", help=argparse.SUPPRESS)
        parser.add_argument("--save-uv", action="store_true", help=argparse.SUPPRESS)
        parser.add_argument("--version", default=os.environ.get("OPERAD_STUDIO_VERSION"))
        parser.add_argument("--wheel", default=os.environ.get("OPERAD_STUDIO_WHEEL"))
        parser.add_argument(
            "--repair",
            action="store_true",
            help="replace the runtime and keep its previous files aside",
        )
        for flag in (
            "skip-web",
            "skip-migrate",
            "reset",
            "backup",
            "force",
            "skip-checksum",
            "no-path",
        ):
            parser.add_argument(f"--{flag}", action="store_true")
        parser.add_argument(
            "--non-interactive",
            action="store_true",
            default=os.environ.get("OPERAD_STUDIO_NONINTERACTIVE") == "1",
        )
        return install(parser.parse_args(argv))
    except PythonInstallError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return PYTHON_INSTALL_FAILED
    except (InstallError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def worker_home() -> str:
    return Path(__file__).read_text(encoding="utf-8").splitlines()[1].removeprefix("# home=")


if __name__ == "__main__":
    sys.exit(main())
