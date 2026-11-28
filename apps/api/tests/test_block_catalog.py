from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from operad_studio.api.main import app
from operad_studio.blocks import ANY, BlockDefinition, BlockRegistry, Port, builtin_registry
from operad_studio.migrations.runner import migrate

_BUILTIN_IDS = [
    "artifact.load",
    "data.load_csv",
    "data.load_excel",
    "data.load_json",
    "deep_learning.cnn_train",
    "deep_learning.fit_vocabulary",
    "deep_learning.image_dataset",
    "deep_learning.load_checkpoint",
    "deep_learning.mlp_predict",
    "deep_learning.mlp_train",
    "deep_learning.text_dataset",
    "deep_learning.transformer_train",
    "eval.classification_metrics",
    "eval.cross_validate",
    "eval.regression_metrics",
    "export.dataset",
    "export.file",
    "features.scale",
    "model.agglomerative_clustering",
    "model.dbscan",
    "model.decision_tree",
    "model.gaussian_mixture",
    "model.gradient_boosting",
    "model.kmeans",
    "model.knn",
    "model.linear_regression",
    "model.load",
    "model.logistic_regression",
    "model.pca",
    "model.random_forest",
    "model.svm",
    "model.train",
    "model.truncated_svd",
    "sink",
    "source",
    "transform",
    "viz.bar",
    "viz.box",
    "viz.correlation_heatmap",
    "viz.histogram",
    "viz.line",
    "viz.scatter",
]


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.fixture
def registry(client: TestClient) -> Iterator[BlockRegistry]:
    """Give one test its own registry without changing the others'."""
    original = app.state.block_registry
    fresh = builtin_registry()
    app.state.block_registry = fresh
    yield fresh
    app.state.block_registry = original


def test_catalog_lists_registered_blocks_sorted_by_id(client: TestClient) -> None:
    response = client.get("/api/blocks")

    assert response.status_code == 200
    assert [block["id"] for block in response.json()] == _BUILTIN_IDS


def test_catalog_entry_describes_ports_and_config(client: TestClient) -> None:
    source = next(block for block in client.get("/api/blocks").json() if block["id"] == "source")

    assert source["name"] == "Source"
    assert source["version"] == "0.1.0"
    assert source["description"] == "Load a dataset from a file."
    assert source["inputs"] == []
    assert source["outputs"] == [
        {
            "name": "data",
            "data_type": {"kind": "dataset", "parameters": []},
            "required": True,
            "alternative_types": [],
        }
    ]
    assert source["config_schema"]["properties"]["path"]["type"] == "string"


def test_catalog_detail_returns_one_block_or_404(client: TestClient) -> None:
    response = client.get("/api/blocks/transform")

    assert response.status_code == 200
    assert response.json()["id"] == "transform"
    assert [port["name"] for port in response.json()["inputs"]] == ["data"]
    cnn = client.get("/api/blocks/deep_learning.cnn_train").json()
    assert cnn["inputs"][0]["alternative_types"] == [{"kind": "tensor_dataset", "parameters": []}]
    assert client.get("/api/blocks/missing").status_code == 404


def test_catalog_reads_the_shared_registry(registry: BlockRegistry, client: TestClient) -> None:
    registry.register(
        BlockDefinition(
            id="custom",
            name="Custom",
            version="1.0.0",
            outputs=(Port(name="value", data_type=ANY),),
        )
    )

    ids = [block["id"] for block in client.get("/api/blocks").json()]
    assert ids == sorted(["custom", *_BUILTIN_IDS])
    assert client.get("/api/blocks/custom").json()["name"] == "Custom"
