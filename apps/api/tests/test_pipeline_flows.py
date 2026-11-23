"""Test-only blocks and graphs that exercise the flow of a realistic pipeline.

These definitions and runners live in the test suite: they are not part of the
app's catalog. The values they pass along are deliberately simple — the point
is to prove that wiring, ordering, input resolution, and output recording work
for a graph with transforms, a split, training, evaluation, prediction, and
plots, not that the numbers mean anything.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from pydantic import BaseModel, Field

from operad_studio.artifacts.models import ArtifactRef
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.blocks import (
    ANY,
    ARTIFACT,
    DATASET,
    MODEL,
    NUMBER,
    STRING,
    BlockDefinition,
    BlockRegistry,
    BlockRunnerRegistry,
    Port,
    list_of,
    map_of,
)
from operad_studio.blocks.context import BlockContext
from operad_studio.pipelines import PipelineExecutor, PipelineManager
from operad_studio.runs.recorder import RunRecorder

_METRICS = map_of(STRING, NUMBER)
_SUMMARY = map_of(STRING, ANY)
_PREDICTIONS = list_of(NUMBER)


class EmptyConfig(BaseModel):
    pass


class TransformConfig(BaseModel):
    name: str = Field(min_length=1)


class TrainConfig(BaseModel):
    estimator: str = Field(min_length=1)


class PlotConfig(BaseModel):
    title: str = Field(min_length=1)


def _definition(
    block_id: str,
    *,
    inputs: tuple[Port, ...] = (),
    outputs: tuple[Port, ...] = (),
    config_model: type[BaseModel] | None = None,
) -> BlockDefinition:
    return BlockDefinition.from_config_model(
        id=block_id,
        name=block_id.replace(".", " ").title(),
        version="1.0.0",
        config_model=config_model or EmptyConfig,
        inputs=inputs,
        outputs=outputs,
    )


DATASET_PORT = Port(name="data", data_type=DATASET)

LOAD = _definition("test.load", outputs=(DATASET_PORT,))
TRANSFORM = _definition(
    "test.transform",
    inputs=(DATASET_PORT,),
    outputs=(DATASET_PORT,),
    config_model=TransformConfig,
)
SPLIT = _definition(
    "test.split",
    inputs=(DATASET_PORT,),
    outputs=(
        Port(name="train", data_type=DATASET),
        Port(name="test", data_type=DATASET),
    ),
)
TRAIN = _definition(
    "test.train",
    inputs=(Port(name="train", data_type=DATASET),),
    outputs=(
        Port(name="model", data_type=MODEL),
        Port(name="metrics", data_type=_METRICS),
    ),
    config_model=TrainConfig,
)
EVALUATE = _definition(
    "test.evaluate",
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="test", data_type=DATASET),
    ),
    outputs=(
        Port(name="score", data_type=NUMBER),
        Port(name="report", data_type=_METRICS),
    ),
)
PREDICT = _definition(
    "test.predict",
    inputs=(
        Port(name="model", data_type=MODEL),
        Port(name="data", data_type=DATASET),
    ),
    outputs=(Port(name="predictions", data_type=_PREDICTIONS),),
)
PLOT = _definition(
    "test.plot",
    inputs=(Port(name="values", data_type=ANY),),
    outputs=(Port(name="plot", data_type=ARTIFACT),),
    config_model=PlotConfig,
)
SUMMARY = _definition(
    "test.summary",
    inputs=(
        Port(name="metrics", data_type=_METRICS),
        Port(name="score", data_type=NUMBER),
        Port(name="plot_a", data_type=ARTIFACT),
        Port(name="plot_b", data_type=ARTIFACT),
    ),
    outputs=(Port(name="summary", data_type=_SUMMARY),),
)
SINK = _definition(
    "test.sink",
    inputs=(Port(name="summary", data_type=_SUMMARY),),
)

BLOCKS = (LOAD, TRANSFORM, SPLIT, TRAIN, EVALUATE, PREDICT, PLOT, SUMMARY, SINK)


def run_load(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"data": {"source": "csv", "rows": 12}}


def run_transform(
    *, config: Mapping[str, Any], inputs: Mapping[str, Any], log: Callable[[str], None]
) -> Mapping[str, Any]:
    settings = TransformConfig.model_validate(config)
    data = dict(inputs["data"])
    data["transforms"] = [*data.get("transforms", []), settings.name]
    log(f"applied {settings.name}")
    return {"data": data}


def run_split(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    data = dict(inputs["data"])
    return {
        "train": {**data, "part": "train"},
        "test": {**data, "part": "test"},
    }


def run_train(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    settings = TrainConfig.model_validate(config)
    return {
        "model": {"estimator": settings.estimator, "trained_on": inputs["train"]},
        "metrics": {"accuracy": 0.9},
    }


def run_evaluate(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        "score": 0.91,
        "report": {"accuracy": 0.91, "loss": 0.12},
    }


def run_predict(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {"predictions": [0.1, 0.9, 0.7]}


def run_plot(
    *,
    config: Mapping[str, Any],
    inputs: Mapping[str, Any],
    context: BlockContext,
    log: Callable[[str], None],
) -> Mapping[str, Any]:
    settings = PlotConfig.model_validate(config)
    ref: ArtifactRef = context.emit_artifact(f"chart:{settings.title}".encode(), kind="plot")
    log(f"generated {settings.title} as {ref.id}")
    return {"plot": ref}


def run_summary(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {
        "summary": {
            "score": inputs["score"],
            "metrics": inputs["metrics"],
            "plots": [inputs["plot_a"].id, inputs["plot_b"].id],
        }
    }


def run_sink(*, config: Mapping[str, Any], inputs: Mapping[str, Any]) -> Mapping[str, Any]:
    return {}


RUNNERS: dict[str, Callable[..., Mapping[str, Any]]] = {
    "test.load": run_load,
    "test.transform": run_transform,
    "test.split": run_split,
    "test.train": run_train,
    "test.evaluate": run_evaluate,
    "test.predict": run_predict,
    "test.plot": run_plot,
    "test.summary": run_summary,
    "test.sink": run_sink,
}


def _registry() -> tuple[BlockRegistry, BlockRunnerRegistry]:
    blocks = BlockRegistry()
    runners = BlockRunnerRegistry()
    for block in BLOCKS:
        blocks.register(block)
        runners.register(block.id, RUNNERS[block.id])
    return blocks, runners


def _instance(block_id: str, block: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"id": block_id, "block": block}
    if config is not None:
        result["config"] = config
    return result


def _link(source: tuple[str, str], target: tuple[str, str]) -> dict[str, Any]:
    return {
        "source": {"block": source[0], "port": source[1]},
        "target": {"block": target[0], "port": target[1]},
    }


def _complex_graph() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A graph with transforms, a split, train/evaluate, predictions, and plots."""
    blocks = [
        _instance("load", "test.load"),
        _instance("clean", "test.transform", {"name": "clean"}),
        _instance("scale", "test.transform", {"name": "scale"}),
        _instance("encode", "test.transform", {"name": "encode"}),
        _instance("split", "test.split"),
        _instance("train", "test.train", {"estimator": "test-estimator"}),
        _instance("evaluate", "test.evaluate"),
        _instance("predict_train", "test.predict"),
        _instance("predict_test", "test.predict"),
        _instance("plot_scores", "test.plot", {"title": "scores"}),
        _instance("plot_predictions", "test.plot", {"title": "predictions"}),
        _instance("plot_extra", "test.plot", {"title": "train predictions"}),
        _instance("summary", "test.summary"),
        _instance("save", "test.sink"),
    ]
    links = [
        _link(("load", "data"), ("clean", "data")),
        _link(("clean", "data"), ("scale", "data")),
        _link(("scale", "data"), ("encode", "data")),
        _link(("encode", "data"), ("split", "data")),
        _link(("split", "train"), ("train", "train")),
        _link(("split", "test"), ("evaluate", "test")),
        _link(("train", "model"), ("evaluate", "model")),
        _link(("train", "model"), ("predict_train", "model")),
        _link(("split", "train"), ("predict_train", "data")),
        _link(("train", "model"), ("predict_test", "model")),
        _link(("split", "test"), ("predict_test", "data")),
        _link(("evaluate", "report"), ("plot_scores", "values")),
        _link(("predict_test", "predictions"), ("plot_predictions", "values")),
        _link(("predict_train", "predictions"), ("plot_extra", "values")),
        _link(("train", "metrics"), ("summary", "metrics")),
        _link(("evaluate", "score"), ("summary", "score")),
        _link(("plot_scores", "plot"), ("summary", "plot_a")),
        _link(("plot_predictions", "plot"), ("summary", "plot_b")),
        _link(("summary", "summary"), ("save", "summary")),
    ]
    return {"name": "end to end flow", "blocks": blocks, "links": links}, links


def test_complex_graph_is_valid_before_it_runs() -> None:
    definition, _ = _complex_graph()
    blocks, _ = _registry()

    report = PipelineManager(blocks).validate(definition)

    assert report.valid
    assert report.issues == ()


def test_complex_graph_runs_in_dependency_order() -> None:
    definition, links = _complex_graph()
    blocks, runners = _registry()
    pipeline = PipelineManager(blocks).parse(definition)
    store = ArtifactStore()
    context = BlockContext(run_id="flow-run", artifacts=store)
    recorder = RunRecorder()

    run = PipelineExecutor(runners).run(pipeline, recorder=recorder, context=context)

    assert run.status.name == "SUCCEEDED"
    results = {result.block: result for result in run.results}
    assert len(results) == 14
    assert all(result.status.name == "SUCCEEDED" for result in results.values())

    positions = {result.block: index for index, result in enumerate(run.results)}
    for link in links:
        assert positions[link["source"]["block"]] < positions[link["target"]["block"]]

    assert results["clean"].outputs["data"]["transforms"] == ["clean"]
    assert results["encode"].outputs["data"]["transforms"] == ["clean", "scale", "encode"]
    assert results["split"].outputs["train"]["part"] == "train"
    assert results["split"].outputs["test"]["part"] == "test"
    assert results["train"].outputs["model"]["estimator"] == "test-estimator"
    assert results["evaluate"].outputs["score"] == 0.91
    assert results["predict_test"].outputs["predictions"] == [0.1, 0.9, 0.7]

    score_plot = results["plot_scores"].outputs["plot"]
    prediction_plot = results["plot_predictions"].outputs["plot"]
    assert isinstance(score_plot, ArtifactRef)
    assert store.read(score_plot) == b"chart:scores"
    assert store.read(prediction_plot) == b"chart:predictions"
    assert results["summary"].outputs["summary"]["plots"] == [score_plot.id, prediction_plot.id]
    assert results["save"].outputs == {}

    recorded = recorder.record
    assert recorded.block("plot_scores").outputs["plot"] == {"id": score_plot.id}
    assert recorded.block("summary").outputs["summary"]["score"] == 0.91
    assert any("applied encode" in entry.message for entry in recorded.block("encode").logs)
    assert any("generated scores" in entry.message for entry in recorded.block("plot_scores").logs)
    assert all(block.outputs is not None for block in recorded.blocks)


def test_complex_graph_reports_a_broken_link() -> None:
    definition, _ = _complex_graph()
    definition["links"][11]["target"]["port"] = "missing"
    blocks, _ = _registry()

    report = PipelineManager(blocks).validate(definition)

    assert not report.valid
    assert [(issue.code, issue.block, issue.port) for issue in report.issues] == [
        ("unknown_port", "plot_scores", "missing"),
        ("missing_required_input", "plot_scores", "values"),
    ]
