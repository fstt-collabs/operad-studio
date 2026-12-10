"""Development tasks for the backend, run through the justfile.

This is not part of the shipped ``operad`` command, which is for end users.
Examples: ``just setup``, ``just dev``, ``just build-web``, ``just db-migrate``.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import signal
import subprocess
import sys
import time
from importlib import import_module
from pathlib import Path
from typing import Protocol
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

cli = import_module("operad_studio.cli.main")
from operad_studio.migrations.runner import (
    IncompatibleDatabaseError,
    MigrationError,
    migrate,
)
from operad_studio.paths import AppPaths, find_repo_root, get_paths

# The API is always on this machine; environment proxies must not intercept it.
# An empty ProxyHandler suppresses build_opener's environment-based one.
_health_opener = build_opener(ProxyHandler({}))
urlopen = _health_opener.open


class _PollableProcess(Protocol):
    """The only process operation needed while waiting for the API."""

    def poll(self) -> int | None: ...


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dev",
        description="Development tasks for Operad Studio (source checkout only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    setup = sub.add_parser("setup", help="install dependencies and apply migrations")
    setup.add_argument(
        "--sync", action="store_true", help="reinstall from the lockfiles"
    )
    setup.add_argument(
        "--skip-web", action="store_true", help="do not install web dependencies"
    )
    setup.set_defaults(func=_setup)

    build = sub.add_parser("build", help="build the web UI into apps/web/dist")
    build.add_argument(
        "--sync", action="store_true", help="reinstall Node dependencies first"
    )
    build.set_defaults(func=_build)

    dev = sub.add_parser("dev", help="run Vite and FastAPI with reload")
    dev.add_argument(
        "--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)"
    )
    dev.add_argument(
        "--api-port", type=int, default=8000, help="API port (default: 8000)"
    )
    dev.add_argument(
        "--web-port", type=int, default=5173, help="Vite port (default: 5173)"
    )
    dev.add_argument(
        "--open",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="open the browser once Vite is ready",
    )
    dev.add_argument("--polling", action="store_true", help="use polling file watchers")
    dev.add_argument("--sync", action="store_true", help="reinstall dependencies first")
    dev.set_defaults(func=_dev)

    database = sub.add_parser("migrate", help="apply database migrations")
    database.set_defaults(func=_migrate)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except MigrationError as exc:
        print(f"dev: {exc}", file=sys.stderr)
        if args.func is _setup and isinstance(exc, IncompatibleDatabaseError):
            installer = (
                r".\scripts\install.ps1 -Source"
                if os.name == "nt"
                else "./scripts/install.sh --source"
            )
            print(
                f"dev: Run {installer} to review clean reinstall options.",
                file=sys.stderr,
            )
        return 1


def _setup(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    _require_repo()

    _ensure_python(paths, sync=True)
    if not args.skip_web:
        cli._ensure_web(paths, sync=True)
    migrate()

    print()
    print("setup complete")
    _print_paths(paths)
    return 0


def _build(args: argparse.Namespace) -> int:
    root = _require_repo()
    paths = get_paths().ensure()
    npm = cli._ensure_web(paths, sync=args.sync)
    dist = cli._build_web(paths, npm)
    print(f"built {dist}")
    print(f"source {root}")
    return 0


def _dev(args: argparse.Namespace) -> int:
    paths = get_paths().ensure()
    root = _require_repo()

    env = cli._app_env(paths)
    env["APP_ENV"] = "development"
    env.pop("STATIC_DIR", None)
    env.pop("OPERAD_STUDIO_STATIC_DIR", None)
    env["VITE_API_PROXY_TARGET"] = f"http://127.0.0.1:{args.api_port}"
    os.environ.update(env)

    python = _ensure_python(paths, sync=args.sync)
    npm = cli._ensure_web(paths, sync=args.sync)
    migrate()

    polling = args.polling or cli._truthy(os.environ.get("OPERAD_STUDIO_POLLING"))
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

    web_url = cli._local_url(args.host, args.web_port)
    print()
    print(f"api  {cli._local_url(args.host, args.api_port)}/api/docs")
    print(f"web  {web_url}")
    print("press ctrl+c to stop")
    print()

    api_process = _spawn(api_cmd, cwd=root / "apps" / "api", env=env)
    try:
        ready = _wait_for_api(api_process, args.host, args.api_port)
    except KeyboardInterrupt:
        _terminate(api_process)
        return 130
    if not ready:
        _terminate(api_process)
        print("dev: API did not become ready within 30 seconds", file=sys.stderr)
        return 1

    processes = [api_process, _spawn(web_cmd, cwd=root / "apps" / "web", env=env)]
    if args.open:
        cli._open_when_ready(web_url)
    return _wait(processes)


def _migrate(_args: argparse.Namespace) -> int:
    get_paths().ensure()
    migrate()
    print("database is up to date")
    return 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _require_repo() -> Path:
    root = find_repo_root()
    if root is None:
        raise SystemExit("dev: this task needs a source checkout")
    return root


def _ensure_python(paths: AppPaths, *, sync: bool = False) -> Path:
    python = cli._venv_python()
    if python.exists() and not sync:
        return python

    uv = cli._find_uv(paths)
    if uv is None:
        raise SystemExit("dev: uv was not found; install it, then retry")

    root = _require_repo()
    cli._run(
        [uv, "sync", "--frozen"], cwd=root / "apps" / "api", env=cli._app_env(paths)
    )
    python = cli._venv_python()
    if not python.exists():
        raise SystemExit("dev: uv sync did not create the Python environment")
    return python


def _print_paths(paths: AppPaths) -> None:
    for name, value in paths.as_dict().items():
        print(f"  {name:<9} {value}")


def _spawn(command: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.Popen:
    print(f"$ {cli._display_command(command)}")
    resolved = cli._platform_command(command)
    if os.name == "nt":
        return subprocess.Popen(
            resolved,
            cwd=cwd,
            env=env,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    return subprocess.Popen(resolved, cwd=cwd, env=env, start_new_session=True)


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


def _wait_for_api(
    process: _PollableProcess,
    host: str,
    port: int,
    *,
    timeout: float = 30,
) -> bool:
    """Wait for FastAPI health before starting Vite and triggering UI requests."""
    connect_host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    if ":" in connect_host:
        connect_host = f"[{connect_host}]"
    url = f"http://{connect_host}:{port}/api/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urlopen(url, timeout=0.5) as response:
                if response.status == 200:
                    return True
        except (OSError, URLError):
            pass
        time.sleep(0.2)
    return False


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


if __name__ == "__main__":
    raise SystemExit(main())
