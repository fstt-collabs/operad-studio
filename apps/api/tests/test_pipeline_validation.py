from typing import Any

import pytest
from fastapi.testclient import TestClient

from operad_studio.blocks import builtin_registry
from operad_studio.migrations.runner import migrate
from operad_studio.pipelines import PipelineManager, ValidationReport


@pytest.fixture(scope="module", autouse=True)
def _migrated_schema() -> None:
    migrate()


def _definition() -> dict[str, Any]:
    return {
        "name": "valid",
        "blocks": [
            {"id": "load", "block": "source", "config": {"path": "in.csv"}},
            {"id": "save", "block": "sink", "config": {"path": "out.csv"}},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "save", "port": "data"},
            }
        ],
    }


def test_valid_draft_has_no_issues() -> None:
    report = PipelineManager(builtin_registry()).validate(_definition())

    assert report == ValidationReport(valid=True, issues=())


def test_config_errors_include_instance_ids_and_nested_paths() -> None:
    report = PipelineManager(builtin_registry()).validate(
        {
            "name": "invalid settings",
            "blocks": [
                {"id": "load", "block": "source", "config": {"path": ""}},
                {"id": "edit", "block": "transform", "config": {"columns": [42]}},
            ],
            "links": [],
        }
    )

    assert not report.valid
    assert [
        (issue.block, issue.field_path)
        for issue in report.issues
        if issue.code == "invalid_block_config"
    ] == [("load", ("path",)), ("edit", ("columns", 0))]


def test_all_issues_are_reported_with_locations_and_severity() -> None:
    definition: dict[str, Any] = {
        "name": "draft",
        "blocks": [
            {"id": "load", "block": "source"},
            {"id": "load", "block": "source"},
            {"id": "save", "block": "sink"},
            {"id": "nope", "block": "missing"},
        ],
        "links": [
            {
                "source": {"block": "load", "port": "data"},
                "target": {"block": "save", "port": "wrong"},
            },
            {
                "source": {"block": "ghost", "port": "data"},
                "target": {"block": "save", "port": "data"},
            },
        ],
    }

    report = PipelineManager(builtin_registry()).validate(definition)

    assert not report.valid
    issues = {issue.code: issue for issue in report.issues}
    assert set(issues) == {
        "duplicate_instance",
        "unknown_block",
        "unknown_instance",
        "unknown_port",
        "missing_required_input",
        "invalid_block_config",
    }
    assert issues["unknown_port"].block == "save"
    assert issues["unknown_port"].port == "wrong"
    assert issues["unknown_port"].side == "input"
    assert issues["unknown_block"].block == "nope"
    assert issues["unknown_instance"].block == "ghost"
    assert issues["missing_required_input"].severity == "warning"
    assert issues["missing_required_input"].block == "save"
    assert issues["missing_required_input"].port == "data"
    assert all(
        issue.severity == "error"
        for code, issue in issues.items()
        if code != "missing_required_input"
    )


def test_incompatible_types_are_reported_without_cascading_missing_input() -> None:
    from operad_studio.blocks import NUMBER, BlockDefinition, BlockRegistry, Port

    number_source = BlockDefinition(
        id="number_source",
        name="Number source",
        version="1.0.0",
        outputs=(Port(name="value", data_type=NUMBER),),
    )
    registry = BlockRegistry()
    for block in builtin_registry().list():
        registry.register(block)
    registry.register(number_source)
    definition: dict[str, Any] = {
        "name": "bad types",
        "blocks": [
            {"id": "num", "block": "number_source"},
            {"id": "save", "block": "sink", "config": {"path": "out.csv"}},
        ],
        "links": [
            {
                "source": {"block": "num", "port": "value"},
                "target": {"block": "save", "port": "data"},
            }
        ],
    }

    report = PipelineManager(registry).validate(definition)

    assert [issue.code for issue in report.issues] == ["incompatible_types"]
    assert report.issues[0].block == "save"
    assert report.issues[0].port == "data"


def test_cycle_is_reported() -> None:
    definition: dict[str, Any] = {
        "name": "cycle",
        "blocks": [
            {"id": "a", "block": "transform"},
            {"id": "b", "block": "transform"},
        ],
        "links": [
            {
                "source": {"block": "a", "port": "data"},
                "target": {"block": "b", "port": "data"},
            },
            {
                "source": {"block": "b", "port": "data"},
                "target": {"block": "a", "port": "data"},
            },
        ],
    }

    report = PipelineManager(builtin_registry()).validate(definition)

    assert [issue.code for issue in report.issues] == ["cycle"]


def test_empty_draft_is_reported_as_an_issue() -> None:
    report = PipelineManager(builtin_registry()).validate({"name": "", "blocks": [], "links": []})

    assert not report.valid
    assert [issue.code for issue in report.issues] == ["no_blocks"]
    assert (
        report.issues[0].message == "Add at least one block before saving or running the pipeline."
    )


def test_validate_endpoint_accepts_drafts_without_storing_them(client: TestClient) -> None:
    valid = client.post("/api/pipelines/validate", json=_definition())
    assert valid.status_code == 200
    assert valid.json() == {"valid": True, "issues": []}

    invalid = client.post(
        "/api/pipelines/validate",
        json={"name": "", "blocks": [], "links": []},
    )
    assert invalid.status_code == 200
    assert invalid.json()["issues"][0] == {
        "code": "no_blocks",
        "message": "Add at least one block before saving or running the pipeline.",
        "severity": "error",
        "block": None,
        "port": None,
        "side": None,
    }


def test_unknown_config_keys_are_a_warning_not_an_error() -> None:
    report = PipelineManager(builtin_registry()).validate(
        {
            "name": "typo",
            "blocks": [
                {
                    "id": "forest",
                    "block": "model.random_forest",
                    "config": {"target": "y", "n_estimtors": 7},
                }
            ],
            "links": [],
        }
    )

    assert all(issue.severity != "error" for issue in report.issues)
    (issue,) = [i for i in report.issues if i.code == "unknown_block_config_key"]
    assert issue.severity == "warning"
    assert issue.block == "forest"
    assert issue.field_path == ("n_estimtors",)
