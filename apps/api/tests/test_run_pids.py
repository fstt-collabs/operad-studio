import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from operad_studio.runs import pids


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reaping relies on Linux procfs")
def test_reap_orphans_stops_a_worker_left_by_a_dead_parent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        pids.write("run-1", worker.pid)

        assert pids.reap_orphans() == ["run-1"]

        deadline = time.monotonic() + 3
        while worker.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert worker.poll() is not None
        assert pids.reap_orphans() == []
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()


def test_reap_orphans_discards_stale_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    directory = tmp_path / "data" / "run-pids"
    directory.mkdir(parents=True)
    (directory / "old.json").write_text('{"pid": 99999999}')

    assert pids.reap_orphans() == []
    assert not (directory / "old.json").exists()


def test_reap_orphans_leaves_an_unidentified_live_pid_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path))
    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        pids.write("run-2", worker.pid)
        path = tmp_path / "data" / "run-pids" / "run-2.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record.pop("start")
        path.write_text(json.dumps(record), encoding="utf-8")

        assert pids.reap_orphans() == []
        assert worker.poll() is None
        assert not path.exists()
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()
