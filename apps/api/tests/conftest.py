import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

# Configure a throwaway home and database before importing the application.
_tmpdir = Path(tempfile.mkdtemp(prefix="operad-studio-tests-"))
os.environ["OPERAD_STUDIO_HOME"] = str(_tmpdir / "home")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir / 'home' / 'data' / 'app.db'}"
os.environ["APP_ENV"] = "test"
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
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
