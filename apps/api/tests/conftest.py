import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

# Configure a throwaway home and database before importing the application.
_tmpdir = Path(tempfile.mkdtemp(prefix="operad-studio-tests-"))
os.environ["OPERAD_STUDIO_HOME"] = str(_tmpdir / "home")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir / 'home' / 'data' / 'app.db'}"
os.environ["APP_ENV"] = "test"
os.environ["OPERAD_STUDIO_SHOW_TEST_BLOCKS"] = "false"
os.environ.pop("STATIC_DIR", None)
os.environ.pop("OPERAD_STUDIO_STATIC_DIR", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from operad_studio.api.main import app  # noqa: E402
from operad_studio.paths import get_paths  # noqa: E402


@pytest.fixture(autouse=True)
def _paths() -> Iterator[None]:
    get_paths().ensure()
    yield


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    # Each fixture still spawns real run workers. Priming a second process for
    # every lifespan competes with those workers on Windows.
    monkeypatch.setattr("operad_studio.api.main.prime_worker_process", lambda: None)
    with TestClient(app) as test_client:
        yield test_client
