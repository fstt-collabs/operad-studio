"""Track worker PIDs so a restart can reap processes left by a dead parent.

A spawned pipeline is a daemon, but a hard kill of the API process leaves its
children running. They would keep writing run events after startup recovery had
already marked their runs failed. A small file per run records the worker's pid
(and, on Linux, its start time) so the next startup can stop stale workers first.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any

from operad_studio.paths import get_paths


def _directory() -> Path:
    path = get_paths().data / "run-pids"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _start_time(pid: int) -> str | None:
    """Return the kernel's start tick for ``pid``, where /proc is available."""
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[21]
    except (OSError, IndexError):
        return None


def write(run_id: str, pid: int | None) -> None:
    """Record the worker for ``run_id``, if it has a pid."""
    if pid is None:
        return
    record: dict[str, Any] = {"pid": pid, "start": _start_time(pid)}
    (_directory() / f"{run_id}.json").write_text(json.dumps(record), encoding="utf-8")


_remove_lock = threading.Lock()


def remove(run_id: str) -> None:
    """Forget the worker once a run has finished or been cancelled."""
    with _remove_lock:
        (_directory() / f"{run_id}.json").unlink(missing_ok=True)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _stop(pid: int) -> None:
    """Stop a known worker, escalating to SIGKILL if SIGTERM is ignored."""
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 1
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.01)
    if _alive(pid):
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


def reap_orphans() -> list[str]:
    """Stop workers left behind by an earlier API process.

    Returns the run ids whose files were reaped. A stale file whose pid no
    longer exists (or has been recycled) is simply removed. Without a
    start-time token there is no way to tell a recycled pid from the original
    worker, so a still-live pid is left alone instead of signalling a stranger.
    """
    directory = _directory()
    reaped: list[str] = []
    for path in directory.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            pid = int(record["pid"])
        except (OSError, ValueError, TypeError, KeyError):
            path.unlink(missing_ok=True)
            continue
        start = record.get("start")
        if _alive(pid) and start is not None and _start_time(pid) == start:
            _stop(pid)
            reaped.append(path.stem)
        path.unlink(missing_ok=True)
    return reaped
