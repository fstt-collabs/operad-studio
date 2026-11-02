from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from operad_studio.api.main import _mount_spa


def _write_frontend(root: Path) -> None:
    (root / "index.html").write_text(
        '<!doctype html><html><body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    assets = root / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log('ok')\n", encoding="utf-8")


def test_spa_serves_index_and_assets(tmp_path: Path) -> None:
    _write_frontend(tmp_path)
    app = FastAPI()
    _mount_spa(app, tmp_path)

    with TestClient(app) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert '<div id="root">' in index.text

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text


def test_spa_falls_back_for_client_routes(tmp_path: Path) -> None:
    _write_frontend(tmp_path)
    app = FastAPI()
    _mount_spa(app, tmp_path)

    with TestClient(app) as client:
        response = client.get("/projects/example/pipelines")

    assert response.status_code == 200
    assert '<div id="root">' in response.text


def test_spa_never_handles_api_routes(tmp_path: Path) -> None:
    _write_frontend(tmp_path)
    app = FastAPI()
    _mount_spa(app, tmp_path)

    with TestClient(app) as client:
        for path in ("/api", "/api/health", "/api/missing"):
            response = client.get(path)
            assert response.status_code == 404, path
            assert "<div" not in response.text
