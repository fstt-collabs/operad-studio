import sqlite3

from fastapi.testclient import TestClient

from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["env"] == "test"
    assert body["database"] == "ok"
    assert body["version"]


def test_api_root(client: TestClient) -> None:
    response = client.get("/api")

    assert response.status_code == 200
    assert response.json()["app"] == "Operad Studio"


def test_unknown_api_route_is_not_the_spa(client: TestClient) -> None:
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404


def test_migrations_apply() -> None:
    migrate()

    with sqlite3.connect(get_paths().db_file) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }

    assert "alembic_version" in tables
