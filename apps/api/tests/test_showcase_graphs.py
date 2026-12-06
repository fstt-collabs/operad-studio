import pytest

from fastapi.testclient import TestClient
from scripts.showcase.examples import Example

from operad_studio.blocks import builtin_registry
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import PipelineManager
from operad_studio.pipelines.errors import PipelineDefinitionError

from scripts.showcase import defective, test_blocks
from scripts.showcase.graphs import node


def test_node_keeps_layout_parameters_out_of_block_config() -> None:
    histogram = node("histogram", "viz.histogram", 2, 1, column="energy")
    assert histogram.config == {"column": "energy"}
    assert histogram.position is not None
    assert histogram.position.x == 640
    assert histogram.position.y == 200


@pytest.mark.parametrize(
    ("example", "issue"),
    [
        (defective.missing_connection("fixture"), "missing_required_input"),
        (defective.incompatible_connection("fixture"), "incompatible_types"),
    ],
)
def test_invalid_example_has_the_intended_editor_diagnostic(example: Example, issue: str) -> None:
    manager = PipelineManager(builtin_registry())
    with pytest.raises(PipelineDefinitionError) as error:
        manager.parse(example.definition.model_dump(mode="json"))
    assert error.value.issue is not None
    assert error.value.issue.code == issue
    assert error.value.issue.block == "fit"
    assert error.value.issue.port == "data"


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


@pytest.mark.parametrize(
    "example",
    [
        test_blocks.ordered_numbers(),
        test_blocks.quick_timer(),
        test_blocks.manual_timer(),
    ],
    ids=lambda example: example.definition.name,
)
def test_hidden_test_graph_still_validates(client: TestClient, example: Example) -> None:
    catalog = client.get("/api/blocks").json()
    assert "Test" not in {block["category"] for block in catalog}
    response = client.post(
        "/api/pipelines/validate", json=example.definition.model_dump(mode="json")
    )
    assert response.status_code == 200
    assert not response.json()["issues"]
