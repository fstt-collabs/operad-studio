from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from operad_studio.api.main import create_app
from operad_studio.api.settings_store import SettingsStore
from operad_studio.migrations.runner import migrate
from operad_studio.paths import get_paths

DEFAULTS = {
    "max_run_workers": 1,
    "max_block_workers": 1,
    "theme": "system",
    "edge_style": "orthogonal",
    "pipeline_switch_view": "fit",
}


@pytest.fixture
def settings_client(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[TestClient]:
    monkeypatch.setenv("OPERAD_STUDIO_HOME", str(tmp_path / "home"))
    migrate()
    monkeypatch.setattr("operad_studio.api.main.prime_worker_process", lambda: None)
    with TestClient(create_app()) as test_client:
        yield test_client


def test_settings_default_to_runtime_config(settings_client: TestClient) -> None:
    response = settings_client.get("/api/settings")

    assert response.status_code == 200
    assert response.json() == DEFAULTS


def test_settings_are_saved_and_loaded_from_app_config(
    settings_client: TestClient,
) -> None:
    updated = {
        "max_run_workers": 3,
        "max_block_workers": 6,
        "theme": "dark",
        "edge_style": "bezier",
        "pipeline_switch_view": "keep",
    }
    response = settings_client.put("/api/settings", json=updated)

    assert response.status_code == 200
    assert response.json() == updated
    assert (get_paths().config / "settings.json").exists()
    with TestClient(create_app()) as restarted:
        assert restarted.get("/api/settings").json() == updated


def test_settings_reject_out_of_range_worker_count(settings_client: TestClient) -> None:
    response = settings_client.put(
        "/api/settings",
        json={"max_run_workers": 0, "max_block_workers": 4},
    )

    assert response.status_code == 422


@pytest.mark.parametrize("content", [b"{invalid", b"\xff"])
def test_unreadable_settings_fall_back_to_defaults(
    settings_client: TestClient,
    tmp_path: Path,
    content: bytes,
) -> None:
    store: SettingsStore = cast(FastAPI, settings_client.app).state.settings_store
    store.path = tmp_path / "settings.json"
    store.path.write_bytes(content)

    assert settings_client.get("/api/settings").json() == DEFAULTS


def test_settings_save_errors_are_reported_without_crashing_app(
    settings_client: TestClient,
    tmp_path: Path,
) -> None:
    store: SettingsStore = cast(FastAPI, settings_client.app).state.settings_store
    blocked_parent = tmp_path / "blocked"
    blocked_parent.write_text("not a directory", encoding="utf-8")
    store.path = blocked_parent / "settings.json"

    response = settings_client.put(
        "/api/settings",
        json={"max_run_workers": 2, "max_block_workers": 4},
    )
    assert response.status_code == 500
    assert settings_client.get("/api/health").status_code == 200
