"""The ``operad`` command.

The CLI owns the local data layout, database migrations, and the dev/start
processes. It is deliberately dependency-light so it can run before a venv
exists and so the Docker dev image can use the same entry point.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path
from threading import Thread

from operad_studio import __version__
from operad_studio.paths import AppPaths, find_repo_root, get_paths

CHUNK_SIZE = 1024 * 1024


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

    setup = sub.add_parser("setup", help="prepare dependencies, the UI, and the database")
    setup.add_argument("--sync", action="store_true", help="reinstall from the lockfiles")
    setup.add_argument("--skip-web", action="store_true", help="do not install or build the UI")
    setup.add_argument("--skip-migrate", action="store_true", help="do not run migrations")
    setup.set_defaults(func=_cmd_setup)

    build = sub.add_parser("build", help="build the web UI into apps/web/dist")
    build.add_argument("--sync", action="store_true", help="reinstall Node dependencies first")
    build.set_defaults(func=_cmd_build)

    dev = sub.add_parser("dev", help="run Vite and FastAPI with reload")
    dev.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    dev.add_argument("--api-port", type=int, default=8000, help="API port (default: 8000)")
    dev.add_argument("--web-port", type=int, default=5173, help="Vite port (default: 5173)")
    dev.add_argument(
        "--open",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="open the browser once Vite is ready",
    )
    dev.add_argument("--polling", action="store_true", help="use polling file watchers")
    dev.add_argument("--sync", action="store_true", help="reinstall dependencies first")
    dev.set_defaults(func=_cmd_dev)

    start = sub.add_parser("start", help="serve the built app from one process")
    start.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    start.add_argument("--port", type=int, default=8000, help="port (default: 8000)")
    start.add_argument(
        "--open",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="open the browser (default: true)",
    )
    start.add_argument("--no-migrate", action="store_true", help="skip database migrations")
    start.set_defaults(func=_cmd_start)

    migrate = sub.add_parser("migrate", help="apply database migrations")
    migrate.set_defaults(func=_cmd_migrate)

    version = sub.add_parser("version", help="print the version")
    version.set_defaults(func=_cmd_version)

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
    try:
        mode = next(
            (
                line.split("=", 1)[1].strip()
                for line in marker.read_text(encoding="utf-8").splitlines()
                if line.startswith("mode=")
            ),
            "",
        )
    except OSError:
        mode = ""
    if mode != "release":
        print(f"operad: no release install marker at {marker}", file=sys.stderr)
        return 1

    targets = [home / name for name in ("app", "tools", "cache")]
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

    launcher = _installed_launcher(home)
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

    for target in targets:
        try:
            if target.is_symlink() or target.is_dir():
                shutil.rmtree(target)
            elif target.exists():
                target.unlink()
        except OSError as exc:
            print(f"operad: could not remove {target}: {exc}", file=sys.stderr)

    if launcher is not None:
        with contextlib.suppress(OSError):
            launcher.unlink()

    with contextlib.suppress(OSError):
        marker.unlink()
    with contextlib.suppress(OSError):
        home.rmdir()

    print("Operad Studio uninstalled.")
    return 0


def _installed_launcher(home: Path) -> Path | None:
    override = os.environ.get("OPERAD_BIN_DIR", "").strip()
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
    print("next: operad setup   (or operad start if this looks complete)")
    return 0


def _cmd_setup(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    root = find_repo_root()

    if root is None:
        if not args.skip_migrate:
            _migrate()
        print("This release is already installed. Data directories are ready.")
        _print_paths(paths)
        return 0

    _ensure_python(paths, sync=True)
    if not args.skip_web:
        npm = _ensure_web(paths, sync=True)
        _build_web(paths, npm)
    if not args.skip_migrate:
        _migrate()

    print()
    print("setup complete")
    _print_paths(paths)
    print()
    print("next: operad start   (or operad dev)")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    root = _require_repo()
    paths = get_paths().ensure()
    npm = _ensure_web(paths, sync=args.sync)
    dist = _build_web(paths, npm)
    print(f"built {dist}")
    print(f"source {root}")
    return 0


def _cmd_migrate(_args: argparse.Namespace) -> int:
    get_paths().ensure()
    _migrate()
    print("database is up to date")
    return 0


def _cmd_start(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    env = _app_env(paths)
    env["APP_ENV"] = "production"
    os.environ.update(env)

    if not args.no_migrate:
        _migrate()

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


def _cmd_dev(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    root = _require_repo()

    env = _app_env(paths)
    env["APP_ENV"] = "development"
    env.pop("STATIC_DIR", None)
    env.pop("OPERAD_STUDIO_STATIC_DIR", None)
    env["VITE_API_PROXY_TARGET"] = f"http://127.0.0.1:{args.api_port}"
    os.environ.update(env)

    python = _ensure_python(paths, sync=args.sync)
    npm = _ensure_web(paths, sync=args.sync)
    _migrate()

    polling = args.polling or _truthy(os.environ.get("OPERAD_STUDIO_POLLING"))
    if polling:
        env["VITE_USE_POLLING"] = "true"
        env["WATCHFILES_FORCE_POLLING"] = "true"

    api_cmd = [
        str(python),
        "-m",
        "uvicorn",
        "operad_studio.api.main:app",
        "--reload",
        "--reload-dir",
        str(root / "apps" / "api" / "src"),
        "--host",
        args.host,
        "--port",
        str(args.api_port),
        "--log-level",
        env.get("LOG_LEVEL", "info").lower(),
    ]
    web_cmd = [
        *npm,
        "run",
        "dev",
        "--",
        "--host",
        args.host,
        "--port",
        str(args.web_port),
    ]

    web_url = _local_url(args.host, args.web_port)
    print()
    print(f"api  {_local_url(args.host, args.api_port)}/api/docs")
    print(f"web  {web_url}")
    print("press ctrl+c to stop")
    print()

    processes = [
        _spawn(api_cmd, cwd=root / "apps" / "api", env=env),
        _spawn(web_cmd, cwd=root / "apps" / "web", env=env),
    ]
    if args.open:
        _open_when_ready(web_url)
    return _wait(processes)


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


def _ensure_python(paths: AppPaths, *, sync: bool = False) -> Path:
    python = _venv_python()
    if python.exists() and not sync:
        return python

    uv = _find_uv(paths)
    if uv is None:
        raise SystemExit("operad: uv was not found. Run the installer or install uv, then retry.")

    root = find_repo_root()
    if root is None:
        raise SystemExit("operad: the Python environment is missing. Reinstall Operad Studio.")

    _run([uv, "sync", "--frozen"], cwd=root / "apps" / "api", env=_app_env(paths))
    python = _venv_python()
    if not python.exists():
        raise SystemExit("operad: uv sync did not create the Python environment")
    return python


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


def _require_repo() -> Path:
    root = find_repo_root()
    if root is None:
        raise SystemExit(
            "operad: this command needs a source checkout. "
            "Use `operad start` from an installed release."
        )
    return root


def _resolved_static(paths: AppPaths) -> Path | None:
    from operad_studio.api.config import get_settings

    del paths
    return get_settings().resolved_static_dir


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------


def _migrate() -> None:
    from alembic import command
    from alembic.config import Config

    from operad_studio.api.config import get_settings

    settings = get_settings()
    migrations = Path(__file__).resolve().parents[1] / "migrations"
    if not migrations.is_dir():
        raise SystemExit("operad: database migrations are missing from this installation")

    config = Config()
    config.set_main_option("script_location", str(migrations))
    config.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(config, "head")


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"$ {_display_command(command)}")
    subprocess.run(_platform_command(command), cwd=cwd, env=env, check=True)


def _spawn(command: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.Popen:
    print(f"$ {_display_command(command)}")
    resolved = _platform_command(command)
    if os.name == "nt":
        return subprocess.Popen(
            resolved,
            cwd=cwd,
            env=env,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    return subprocess.Popen(resolved, cwd=cwd, env=env, start_new_session=True)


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


def _terminate(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return

    with contextlib.suppress(OSError):
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                check=False,
            )
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)

    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def _wait(processes: list[subprocess.Popen]) -> int:
    try:
        while True:
            for process in processes:
                code = process.poll()
                if code is not None:
                    return code
            time.sleep(0.2)
    except KeyboardInterrupt:
        return 130
    finally:
        for process in processes:
            _terminate(process)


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


def _print_paths(paths: AppPaths) -> None:
    for name, value in paths.as_dict().items():
        print(f"  {name:<9} {value}")
