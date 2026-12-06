from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from operad_studio.api.config import get_settings
from operad_studio.api.main import app
from operad_studio.blocks import ANY, BlockDefinition, BlockRegistry, Port, builtin_registry
from operad_studio.migrations.runner import migrate

_BUILTIN_IDS = [
    "artifact.load",
    "data.cast_columns",
    "data.date_features",
    "data.drop_columns",
    "data.encode_categorical",
    "data.filter_rows",
    "data.group_by",
    "data.handle_missing",
    "data.join",
    "data.k_fold_split",
    "data.load_csv",
    "data.load_excel",
    "data.load_json",
    "data.rename_columns",
    "data.sample",
    "data.select_columns",
    "data.train_test_split",
    "deep_learning.cnn_train",
    "deep_learning.fit_vocabulary",
    "deep_learning.image_dataset",
    "deep_learning.load_checkpoint",
    "deep_learning.mlp_predict",
    "deep_learning.mlp_train",
    "deep_learning.text_dataset",
    "deep_learning.transformer_train",
    "eval.classification_metrics",
    "eval.compare_models",
    "eval.cross_validate",
    "eval.regression_metrics",
    "export.dataset",
    "export.file",
    "features.fit_scaler",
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
    "model.predict",
    "model.predict_proba",
    "model.random_forest",
    "model.svm",
    "model.train",
    "model.transform",
    "model.truncated_svd",
    "sink",
    "source",
    "test.collect_numbers",
    "test.number",
    "test.sleep",
    "transform",
    "viz.bar",
    "viz.box",
    "viz.confusion_matrix",
    "viz.correlation_heatmap",
    "viz.feature_importance",
    "viz.histogram",
    "viz.line",
    "viz.precision_recall_curve",
    "viz.residual_plot",
    "viz.roc_curve",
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
    response = client.get("/api/blocks", params={"include_hidden": True})

    assert response.status_code == 200
    assert [block["id"] for block in response.json()] == _BUILTIN_IDS


def test_catalog_excludes_the_test_category_by_default(client: TestClient) -> None:
    blocks = client.get("/api/blocks").json()
    assert blocks
    assert all(block["category"] != "Test" for block in blocks)
    assert all(not block["hidden_from_library"] for block in blocks)


def test_catalog_marks_hidden_definitions_for_graph_consumers(client: TestClient) -> None:
    blocks = client.get("/api/blocks", params={"include_hidden": True}).json()
    assert {block["id"] for block in blocks if block["hidden_from_library"]} == {
        "source",
        "transform",
        "sink",
        "test.number",
        "test.collect_numbers",
        "test.sleep",
    }


def test_catalog_opt_in_includes_test_blocks(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "show_test_blocks", True)
    blocks = client.get("/api/blocks").json()
    assert [block["id"] for block in blocks] == _BUILTIN_IDS
    assert not any(block["hidden_from_library"] for block in blocks)


def test_catalog_filter_uses_category_instead_of_ids(
    registry: BlockRegistry, client: TestClient
) -> None:
    registry.register(
        BlockDefinition(id="plugin.hidden", name="Hidden", version="1", category="Test")
    )
    registry.register(BlockDefinition(id="test.visible", name="Visible", version="1"))
    ids = {block["id"] for block in client.get("/api/blocks").json()}
    assert "plugin.hidden" not in ids
    assert "test.visible" in ids


def test_catalog_entry_describes_ports_and_config(client: TestClient) -> None:
    blocks = client.get("/api/blocks", params={"include_hidden": True}).json()
    source = next(block for block in blocks if block["id"] == "source")

    assert source["name"] == "Source"
    assert source["version"] == "0.1.0"
    assert source["category"] == "Test"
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

    ids = [
        block["id"] for block in client.get("/api/blocks", params={"include_hidden": True}).json()
    ]
    assert ids == sorted(["custom", *_BUILTIN_IDS])
    custom = client.get("/api/blocks/custom").json()
    assert custom["name"] == "Custom"
    assert custom["category"] is None


@pytest.mark.parametrize("category", [" ", " Train", "Train "])
def test_block_category_rejects_surrounding_whitespace(category: str) -> None:
    with pytest.raises(ValidationError, match="category must be non-empty"):
        BlockDefinition(id="custom.block", name="Block", version="1", category=category)


def test_builtin_blocks_declare_categories() -> None:
    assert all(block.category for block in builtin_registry().list())


@pytest.mark.parametrize(
    ("block_id", "has_data"),
    [
        ("viz.roc_curve", True),
        ("viz.precision_recall_curve", True),
        ("viz.confusion_matrix", True),
        ("viz.residual_plot", True),
        ("viz.feature_importance", False),
    ],
)
def test_catalog_describes_diagnostic_blocks(
    client: TestClient, block_id: str, has_data: bool
) -> None:
    response = client.get(f"/api/blocks/{block_id}")
    assert response.status_code == 200
    block = response.json()
    expected_inputs = (
        [("model", "model"), ("data", "dataset")] if has_data else [("model", "model")]
    )
    assert [
        (port["name"], port["data_type"]["kind"]) for port in block["inputs"]
    ] == expected_inputs
    assert all(port["required"] for port in block["inputs"])
    assert [(port["name"], port["data_type"]["kind"]) for port in block["outputs"]] == [
        ("plot", "artifact")
    ]
    schema = block["config_schema"]
    assert schema.get("required", []) == (["target"] if has_data else [])
    assert set(schema["properties"]) == (
        {"target", "features", "title"} if has_data else {"title", "top_n"}
    )
