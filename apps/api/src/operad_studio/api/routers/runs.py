"""HTTP routes for starting and inspecting background pipeline runs."""

from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.schemas import RunDetail, RunMetrics, RunSummary, StartedRun, StartRunRequest
from operad_studio.blocks import BlockRegistry
from operad_studio.pipelines import PipelineDefinitionError, PipelineManager, RunStatus
from operad_studio.runs.models import RunRecord
from operad_studio.runs.supervisor import RunSupervisor

router = APIRouter(tags=["runs"])


def _get_supervisor(request: Request) -> RunSupervisor:
    supervisor: RunSupervisor = request.app.state.supervisor
    return supervisor


def _get_pipeline_store(request: Request) -> PipelineStore:
    store: PipelineStore = request.app.state.pipeline_store
    return store


def _get_block_registry(request: Request) -> BlockRegistry:
    registry: BlockRegistry = request.app.state.block_registry
    return registry


SupervisorDep = Annotated[RunSupervisor, Depends(_get_supervisor)]
PipelineStoreDep = Annotated[PipelineStore, Depends(_get_pipeline_store)]
BlockRegistryDep = Annotated[BlockRegistry, Depends(_get_block_registry)]


def _summary(record: RunRecord) -> RunSummary:
    return RunSummary(
        id=record.id,
        pipeline=record.pipeline,
        status=record.status,
        started_at=record.started_at,
        finished_at=record.finished_at,
    )


def _run_metrics(record: RunRecord) -> tuple[RunMetrics, ...]:
    """Extract the stable metric view from recorded block outputs."""
    results: list[RunMetrics] = []
    for block in record.blocks:
        output = block.outputs.get("metrics")
        if not isinstance(output, Mapping) or output.get("kind") != "metrics":
            continue
        values = output.get("values")
        if not isinstance(values, Mapping):
            continue
        numeric_values = {
            name: float(value) if isinstance(value, (int, float)) else None
            for name, value in values.items()
            if isinstance(name, str) and name
            and (value is None or isinstance(value, (int, float)))
        }
        if not numeric_values:
            continue
        results.append(RunMetrics(block=block.block, status=block.status, values=numeric_values))
    return tuple(results)


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(
    body: StartRunRequest,
    supervisor: SupervisorDep,
    store: PipelineStoreDep,
    registry: BlockRegistryDep,
) -> StartedRun:
    """Validate a stored pipeline and start it in the background."""
    stored = store.get(body.pipeline_id)
    if stored is None:
        raise HTTPException(status_code=404, detail=f"unknown pipeline {body.pipeline_id!r}")
    try:
        pipeline = PipelineManager(registry).parse(stored.definition.model_dump(mode="json"))
    except PipelineDefinitionError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return StartedRun(
        run_id=supervisor.start(pipeline, project_id=stored.project_id),
        status=RunStatus.PENDING,
    )


@router.get("/runs")
def list_runs(
    supervisor: SupervisorDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[RunSummary]:
    """List runs, most recently started first."""
    return [_summary(record) for record in supervisor.store.list(limit=limit)]


@router.get("/runs/{run_id}")
def get_run(run_id: str, supervisor: SupervisorDep) -> RunDetail:
    """Return a run's record, logs, and events."""
    record = supervisor.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return RunDetail(
        id=record.id,
        pipeline=record.pipeline,
        status=record.status,
        started_at=record.started_at,
        finished_at=record.finished_at,
        blocks=record.blocks,
        metrics=_run_metrics(record),
        logs=record.logs,
        events=tuple(supervisor.store.events(run_id)),
    )


@router.post("/runs/{run_id}/cancel", status_code=status.HTTP_202_ACCEPTED)
def cancel_run(run_id: str, supervisor: SupervisorDep) -> RunSummary:
    """Request cancellation of an active run."""
    if not supervisor.cancel(run_id):
        record = supervisor.get(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
        raise HTTPException(status_code=409, detail="run is not active")
    record = supervisor.get(run_id)
    assert record is not None
    return _summary(record)
