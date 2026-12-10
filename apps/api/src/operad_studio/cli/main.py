"""The ``operad`` command for end users.

It exposes starting the app, inspecting the data layout, and managing releases.
Development tasks live in ``scripts/dev.py`` and the justfile. The CLI stays
dependency-light so it can run before a venv exists and so the Docker dev
image can use the same entry point.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path
from threading import Thread

from operad_studio import __version__
from operad_studio.cli.update import release_app_lock, update
from operad_studio.paths import AppPaths, find_repo_root, get_paths
from operad_studio.releases import (
    ReleaseError,
    installed_launcher,
    read_install_marker,
    release_install,
)

CHUNK_SIZE = 1024 * 1024
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # `operad doctor | head` and similar pipelines should exit quietly.
        with contextlib.suppress(OSError):
            sys.stdout.close()
        return 0
    except subprocess.CalledProcessError as exc:
        print(f"operad: command failed with exit code {exc.returncode}", file=sys.stderr)
        return exc.returncode or 1
    except (ReleaseError, OSError) as exc:
        print(f"operad: {exc}", file=sys.stderr)
        return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="operad",
        description="Run Operad Studio locally.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    paths = sub.add_parser("paths", help="show the app data directories")
    paths.add_argument("--json", action="store_true", help="print JSON")
    paths.add_argument("--ensure", action="store_true", help="create missing directories")
    paths.set_defaults(func=_cmd_paths)

    doctor = sub.add_parser("doctor", help="check the toolchain and data layout")
    doctor.set_defaults(func=_cmd_doctor)

    start = sub.add_parser("start", help="serve the built app from one process")
    start.add_argument("--host", default=DEFAULT_HOST, help="bind address (default: 127.0.0.1)")
    start.add_argument("--port", type=int, default=DEFAULT_PORT, help="port (default: 8000)")
    start.add_argument(
        "--open",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="open the browser (default: true)",
    )
    start.set_defaults(func=_cmd_start)

    mcp = sub.add_parser("mcp", help="connect an MCP client to the running app over stdio")
    mcp.add_argument(
        "--url", default=f"http://{DEFAULT_HOST}:{DEFAULT_PORT}", help="Studio API origin"
    )
    mcp.add_argument("--allow-write", action="store_true", help="enable tools that change Studio")
    mcp.add_argument(
        "--allow-destructive",
        action="store_true",
        help="enable permanent deletion and pruning (requires --allow-write)",
    )
    mcp.set_defaults(func=_cmd_mcp)

    version = sub.add_parser("version", help="print the version")
    version.set_defaults(func=_cmd_version)

    update_command = sub.add_parser("update", help="update this installed release")
    update_mode = update_command.add_mutually_exclusive_group()
    update_mode.add_argument("--check", action="store_true", help="check and print release notes")
    update_mode.add_argument(
        "--backup", action="store_true", help="back up local data before updating"
    )
    update_command.add_argument("--yes", action="store_true", help="do not prompt before updating")
    update_command.set_defaults(func=update)

    uninstall = sub.add_parser("uninstall", help="remove this installed release")
    uninstall.add_argument("--data", action="store_true", help="also remove local data")
    uninstall.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    uninstall.set_defaults(func=_cmd_uninstall)

    return parser


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _cmd_version(_args: argparse.Namespace) -> int:
    print(__version__)
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    from operad_studio.mcp_server.server import local_origin, serve

    if args.allow_destructive and not args.allow_write:
        print("operad mcp: --allow-destructive requires --allow-write", file=sys.stderr)
        return 2
    try:
        origin = local_origin(args.url)
    except ValueError as error:
        print(f"operad mcp: {error}", file=sys.stderr)
        return 2
    serve(origin, allow_write=args.allow_write, allow_destructive=args.allow_destructive)
    return 0


def _cmd_uninstall(args: argparse.Namespace) -> int:
    """Remove an installed release, but never user data unless asked.

    Only fixed children of the app home are removed, and only when the home
    carries the marker written by the installer. A source checkout is never
    removed from here.
    """

    if find_repo_root() is not None:
        print(
            "operad: uninstall is for installed releases; "
            "remove the checkout and its environments yourself",
            file=sys.stderr,
        )
        return 1

    paths = get_paths()
    home = paths.home.resolve()
    if home == Path(home.anchor) or home == Path.home().resolve():
        print(f"operad: refusing to uninstall from {home}", file=sys.stderr)
        return 1

    marker = home / ".operad-studio-install"
    install = read_install_marker(home)
    if install.get("mode", "").strip() != "release":
        print(f"operad: no release install marker at {marker}", file=sys.stderr)
        return 1

    targets = [home / name for name in ("app", "tools", "cache")]
    if os.name == "nt" and Path(sys.executable).resolve().is_relative_to(home):
        print(
            "operad: run the Windows operad.cmd launcher to uninstall the bundled runtime",
            file=sys.stderr,
        )
        return 1
    if args.data:
        for path in (
            paths.data,
            paths.projects,
            paths.models,
            paths.outputs,
            paths.logs,
            paths.config,
        ):
            resolved = path.resolve()
            if resolved != home and resolved.is_relative_to(home):
                targets.append(resolved)

    launcher = installed_launcher(home, install.get("bin"))
    print(f"Removing Operad Studio from {home}")
    for target in targets:
        print(f"  {target}")
    if launcher is not None:
        print(f"  {launcher}")
    if not args.data:
        print("(local data is kept; pass --data to remove it)")

    if not args.yes:
        try:
            reply = input("Remove these paths? [y/N] ")
        except EOFError:
            print("operad: not a terminal; pass --yes to confirm", file=sys.stderr)
            return 1
        if reply.strip().lower() not in {"y", "yes"}:
            print("operad: aborted", file=sys.stderr)
            return 1

    try:
        for target in targets:
            if target.is_symlink() or target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        if launcher is not None:
            launcher.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)
    except OSError as exc:
        print(f"operad: uninstall incomplete: {exc}", file=sys.stderr)
        return 1
    with contextlib.suppress(OSError):
        home.rmdir()

    print("Operad Studio uninstalled.")
    return 0


def _cmd_paths(args: argparse.Namespace) -> int:
    paths = get_paths()
    if args.ensure:
        paths.ensure()
    if args.json:
        print(json.dumps(paths.as_dict(), indent=2))
    else:
        for name, value in paths.as_dict().items():
            print(f"{name:<10} {value}")
    return 0


def _cmd_doctor(_args: argparse.Namespace) -> int:
    paths = get_paths()
    root = find_repo_root()
    uv = _find_uv(paths)
    npm = _find_npm()
    python = _venv_python()
    static = _resolved_static(paths)

    print(f"operad       {__version__}")
    print(f"repo         {root if root is not None else '(installed release)'}")
    print(f"platform     {platform.system()} {platform.machine()}")
    print(f"python       {sys.version.split()[0]} ({sys.executable})")
    print(f"uv           {_version_of([uv, '--version']) if uv else 'missing'}")
    print(f"node         {_version_of(_which_version('node'))}")
    print(f"npm          {_version_of([*npm, '--version']) if npm else 'missing'}")
    print(f"venv         {python} [{'ok' if python.exists() else 'missing'}]")
    print(f"web deps     {'ok' if _web_deps_installed() else 'missing'}")
    print(f"web build    {static if static is not None else 'missing'}")
    print()

    for name, value in paths.as_dict().items():
        state = "ok" if Path(value).exists() else "missing"
        print(f"{name:<10} {value} [{state}]")

    print()
    print("next: operad start")
    return 0


def _cmd_start(args: argparse.Namespace) -> int:
    if release_install() is None:
        return _start_app(args)
    with release_app_lock(get_paths().home):
        if (release_install() or {}).get("version") != __version__:
            raise ReleaseError("The installed release changed. Run `operad start` again.")
        return _start_app(args)


def _start_app(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    env = _app_env(paths)
    env["APP_ENV"] = "production"
    os.environ.update(env)

    from operad_studio.migrations.runner import MigrationError, migrate

    try:
        migrate()
    except MigrationError as exc:
        print(f"operad: {exc}", file=sys.stderr)
        return 1

    static = _resolved_static(paths)
    if static is None:
        root = find_repo_root()
        if root is None:
            raise SystemExit("operad: the bundled web UI is missing. Reinstall Operad Studio.")
        print("web UI not built yet; building it now")
        npm = _ensure_web(paths)
        _build_web(paths, npm)
        static = _resolved_static(paths)

    if static is None:
        raise SystemExit("operad: could not find a web build to serve")

    os.environ["OPERAD_STUDIO_STATIC_DIR"] = str(static)
    url = _local_url(args.host, args.port)
    print()
    print(f"app  {url}")
    print("press ctrl+c to stop")
    print()

    if args.open:
        _open_when_ready(url)

    import uvicorn

    uvicorn.run(
        "operad_studio.api.main:app",
        host=args.host,
        port=args.port,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
    )
    return 0


# ---------------------------------------------------------------------------
# Environments
# ---------------------------------------------------------------------------


def _app_env(paths: AppPaths) -> dict[str, str]:
    env = os.environ.copy()
    env["OPERAD_STUDIO_HOME"] = str(paths.home)
    root = find_repo_root()
    if root is not None:
        env["OPERAD_STUDIO_ROOT"] = str(root)
    env["UV_PROJECT_ENVIRONMENT"] = str(_venv_dir())
    env.setdefault("UV_PYTHON_INSTALL_DIR", str(paths.tools / "python"))
    env.setdefault("UV_CACHE_DIR", str(paths.cache / "uv"))
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def _venv_dir() -> Path:
    override = os.environ.get("UV_PROJECT_ENVIRONMENT", "").strip()
    if override:
        return Path(override).expanduser()
    root = find_repo_root()
    if root is not None:
        return root / "apps" / "api" / ".venv"
    return Path(sys.prefix)


def _venv_python() -> Path:
    executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    expected = _venv_dir() / executable
    if expected.exists():
        return expected
    current = Path(sys.executable)
    if current.parent == expected.parent:
        return current
    return expected


def _find_uv(paths: AppPaths) -> str | None:
    found = shutil.which("uv")
    if found:
        return found
    for name in ("uv.exe", "uv"):
        candidate = paths.tools / name
        if candidate.is_file():
            return str(candidate)
    return None


def _find_npm() -> list[str] | None:
    found = shutil.which("npm")
    return [found] if found else None


def _ensure_web(paths: AppPaths, *, sync: bool = False) -> list[str]:
    npm = _find_npm()
    if npm is None:
        raise SystemExit(
            "operad: Node.js/npm was not found. Install Node.js 22+ and retry, "
            "or use the Docker dev environment with `just dev-docker`."
        )

    if sync or not _web_deps_ready(paths):
        npm_install = [*npm, "ci", "--include=dev"]
        _run(npm_install, cwd=_web_dir(), env=_app_env(paths))
        _stamp_web_deps()
    return npm


def _lock_digest(lockfile: Path) -> str:
    try:
        return hashlib.sha256(lockfile.read_bytes()).hexdigest()
    except OSError:
        return ""


def _web_deps_installed() -> bool:
    root = find_repo_root()
    if root is None:
        return False
    return (root / "apps" / "web" / "node_modules" / "vite" / "package.json").is_file()


def _web_deps_ready(_paths: AppPaths) -> bool:
    if not _web_deps_installed():
        return False

    node_modules = _web_dir() / "node_modules"
    stamp = node_modules / ".operad-lock"
    expected = _lock_digest(_web_dir() / "package-lock.json")
    if not stamp.is_file():
        _stamp_web_deps()
        return True
    try:
        return stamp.read_text(encoding="utf-8").strip() == expected
    except OSError:
        return False


def _stamp_web_deps() -> None:
    digest = _lock_digest(_web_dir() / "package-lock.json")
    if not digest:
        return
    with contextlib.suppress(OSError):
        (_web_dir() / "node_modules" / ".operad-lock").write_text(f"{digest}\n", encoding="utf-8")


def _build_web(paths: AppPaths, npm: list[str]) -> Path:
    _run([*npm, "run", "build"], cwd=_web_dir(), env=_app_env(paths))
    dist = _web_dir() / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("operad: the web build did not produce apps/web/dist/index.html")
    return dist


def _web_dir() -> Path:
    root = find_repo_root()
    if root is None:
        raise SystemExit("operad: this command needs a source checkout")
    return root / "apps" / "web"


def _resolved_static(paths: AppPaths) -> Path | None:
    from operad_studio.api.config import get_settings

    del paths
    return get_settings().resolved_static_dir


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"$ {_display_command(command)}")
    subprocess.run(_platform_command(command), cwd=cwd, env=env, check=True)


def _platform_command(command: list[str]) -> list[str] | str:
    if os.name != "nt" or not command:
        return command
    suffix = Path(command[0]).suffix.lower()
    if suffix in {".cmd", ".bat"}:
        return _windows_batch_command(command)
    return command


def _windows_batch_command(command: list[str]) -> str:
    """Build a ``cmd.exe`` invocation for a ``.cmd``/``.bat`` shim.

    ``cmd /s /c`` strips the first and last quote of the command string. When
    the shim path is quoted because it contains spaces (for example
    ``C:\\Program Files\\nodejs\\npm.CMD``), that is the only quoting, so cmd
    removes it and then splits the path at the space. Wrapping the whole
    command in a second pair of quotes keeps the path quoted after cmd's own
    quote stripping.
    """

    comspec = subprocess.list2cmdline([os.environ.get("COMSPEC", "cmd.exe")])
    command_line = subprocess.list2cmdline(command)
    return f'{comspec} /d /s /c "{command_line}"'


def _display_command(command: list[str]) -> str:
    return " ".join(f'"{part}"' if " " in part else part for part in command)


def _open_when_ready(url: str) -> None:
    if _truthy(os.environ.get("OPERAD_STUDIO_NO_BROWSER")) or Path("/.dockerenv").exists():
        return
    if _truthy(os.environ.get("CI")):
        return

    def worker() -> None:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    if response.status < 500:
                        webbrowser.open(url)
                        return
            except OSError:
                time.sleep(0.5)

    Thread(target=worker, daemon=True).start()


def _local_url(host: str, port: int) -> str:
    display = "127.0.0.1" if host in {"", "0.0.0.0", "::"} else host
    return f"http://{display}:{port}"


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _which_version(name: str) -> list[str] | None:
    found = shutil.which(name)
    return [found, "--version"] if found else None


def _version_of(command: list[str] | None) -> str:
    if command is None:
        return "missing"
    try:
        result = subprocess.run(
            _platform_command(command),
            capture_output=True,
            check=False,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "missing"
    lines = (result.stdout or result.stderr).strip().splitlines()
    return lines[0] if lines else "unknown"
