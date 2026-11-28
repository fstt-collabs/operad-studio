import pytest
from fastapi.testclient import TestClient

from operad_studio.api.main import app
from operad_studio.migrations.runner import migrate


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


def test_artifact_content_endpoint_returns_bytes_and_image_type(client: TestClient) -> None:
    store = app.state.artifact_store
    image = b"\x89PNG\r\n\x1a\nchart bytes"
    reference = store.write(image, kind="plot", block="plot", run="a" * 32)

    response = client.get(f"/api/artifacts/{reference.id}/content")

    assert response.status_code == 200
    assert response.content == image
    assert response.headers["content-type"] == "image/png"
    assert (
        response.headers["content-disposition"] == f'attachment; filename="artifact-{reference.id}"'
    )


def test_artifact_content_endpoint_returns_404_for_unknown_id(client: TestClient) -> None:
    response = client.get(f"/api/artifacts/{'0' * 32}/content")

    assert response.status_code == 404
