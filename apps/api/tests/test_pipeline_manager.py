import json
from pathlib import Path

import pytest

from operad_studio.blocks import builtin_registry
from operad_studio.pipelines import PipelineDefinitionError, PipelineManager


def _write(path: Path, data: object) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_reads_a_json_definition(tmp_path: Path) -> None:
    source = _write(
        tmp_path / "pipeline.json",
        {
            "name": "example",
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
        },
    )

    pipeline = PipelineManager(builtin_registry()).load(source)

    assert pipeline.name == "example"
    assert [step.id for step in pipeline.steps] == ["load", "save"]


def test_load_reports_invalid_json(tmp_path: Path) -> None:
    source = tmp_path / "broken.json"
    source.write_text("{not json", encoding="utf-8")

    with pytest.raises(PipelineDefinitionError, match="invalid JSON"):
        PipelineManager(builtin_registry()).load(source)


def test_parse_reports_invalid_structure() -> None:
    with pytest.raises(PipelineDefinitionError, match="invalid pipeline definition"):
        PipelineManager(builtin_registry()).parse({"blocks": []})
