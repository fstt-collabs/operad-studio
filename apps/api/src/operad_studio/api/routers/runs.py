"""HTTP routes for starting and inspecting background pipeline runs."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from operad_studio.api.pipeline_store import PipelineStore
from operad_studio.api.routers.artifacts import ArtifactStoreDep
from operad_studio.api.routers.data_files import DataFileStoreDep
from operad_studio.api.run_snapshot_checks import check_block_versions, check_input
from operad_studio.api.schemas import (
    ArtifactInfo,
    RunDetail,
    RunSummary,
    StartedRun,
    StartRunRequest,
)
from operad_studio.blocks import BlockRegistry
from operad_studio.blocks.context import BlockContext
from operad_studio.pipelines import PipelineDefinitionError, PipelineManager, RunStatus
from operad_studio.pipelines.models import PipelineDefinition, WiredPipeline
from operad_studio.runs.events import RunEvent
from operad_studio.runs.models import RunRecord
from operad_studio.runs.snapshots import RunSnapshot
from operad_studio.runs.supervisor import RunSupervisor

router = APIRouter(tags=["runs"])

_TERMINAL = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.SKIPPED}
)
_POLL_SECONDS = 0.1
"""How often a stream checks the event log while a run is in flight."""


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
        pipeline_id=record.pipeline_id,
        status=record.status,
        started_at=record.started_at,
        finished_at=record.finished_at,
    )


def _detail(record: RunRecord, *, events: tuple[RunEvent, ...] = ()) -> RunDetail:
    return RunDetail(
        id=record.id,
        pipeline=record.pipeline,
        pipeline_id=record.pipeline_id,
        status=record.status,
        started_at=record.started_at,
        finished_at=record.finished_at,
        snapshot_available=record.snapshot_available,
        issue=record.issue,
        blocks=record.blocks,
        logs=record.logs,
        events=events,
    )


@router.post("/runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(
    body: StartRunRequest,
    supervisor: SupervisorDep,
    store: PipelineStoreDep,
    registry: BlockRegistryDep,
) -> StartedRun:
    """Validate a pipeline and start it in the background.

    A stored ``pipeline_id`` runs that definition and is linked to its project.
    An inline ``definition`` runs an unsaved draft without storing it; the
    optional ``project_id`` gives it access to that project's files and
    artifacts, matching what the same pipeline would see once saved.
    """
    project_id: str | None = None
    pipeline_id = body.pipeline_id
    if body.pipeline_id is not None:
        stored = store.get(body.pipeline_id)
        if stored is None:
            raise HTTPException(status_code=404, detail=f"unknown pipeline {body.pipeline_id!r}")
        source = stored.definition
        project_id = stored.project_id
    else:
        assert body.definition is not None
        source = body.definition
        project_id = body.project_id
        if body.draft_pipeline_id is not None:
            stored = store.get(body.draft_pipeline_id)
            if stored is None or (project_id is not None and project_id != stored.project_id):
                raise HTTPException(status_code=404, detail="Draft pipeline not found in project")
            pipeline_id = stored.id
            project_id = stored.project_id
    pipeline = _parse_pipeline(source, registry)
    return StartedRun(
        run_id=supervisor.start(
            pipeline,
            project_id=project_id,
            pipeline_id=pipeline_id,
            snapshot=RunSnapshot.capture(source, pipeline),
        ),
        status=RunStatus.PENDING,
    )


def _parse_pipeline(source: PipelineDefinition, registry: BlockRegistry) -> WiredPipeline:
    try:
        return PipelineManager(registry).parse(source.model_dump(mode="json"))
    except PipelineDefinitionError as error:
        issue = error.issue
        raise HTTPException(
            status_code=422,
            detail={
                "message": str(error),
                "issues": [issue.model_dump(exclude_none=True)] if issue else [],
            },
        ) from error


@router.get("/runs")
def list_runs(
    supervisor: SupervisorDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    pipeline_id: str | None = None,
) -> list[RunSummary]:
    """List runs, most recently started first."""
    return [
        _summary(record) for record in supervisor.store.list(limit=limit, pipeline_id=pipeline_id)
    ]


@router.get("/runs/{run_id}")
def get_run(run_id: str, supervisor: SupervisorDep) -> RunDetail:
    """Return a run's record, logs, and events."""
    record = supervisor.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return _detail(record, events=tuple(supervisor.store.events(run_id)))


def _get_snapshot(
    run_id: str, supervisor: RunSupervisor
) -> tuple[RunSnapshot, str | None, str | None]:
    record = supervisor.store.snapshot(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    snapshot, project_id, pipeline_id = record
    if snapshot is None:
        raise HTTPException(status_code=409, detail="This run has no saved snapshot.")
    return snapshot, project_id, pipeline_id


@router.get("/runs/{run_id}/snapshot")
def get_run_snapshot(run_id: str, supervisor: SupervisorDep) -> RunSnapshot:
    snapshot, _, _ = _get_snapshot(run_id, supervisor)
    return snapshot


@router.post("/runs/{run_id}/rerun", status_code=status.HTTP_202_ACCEPTED)
def rerun_snapshot(
    run_id: str,
    supervisor: SupervisorDep,
    registry: BlockRegistryDep,
    data_files: DataFileStoreDep,
    artifacts: ArtifactStoreDep,
) -> StartedRun:
    """Start a new run from the recorded graph and dependency identities."""
    record = supervisor.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    if record.status not in _TERMINAL:
        raise HTTPException(status_code=409, detail="Wait for the original run to finish.")
    snapshot, project_id, pipeline_id = _get_snapshot(run_id, supervisor)
    context = BlockContext(
        run_id="", project_id=project_id, data_files=data_files, artifacts=artifacts
    )
    issues = check_block_versions(snapshot, registry)
    issues.extend(
        issue
        for dependency in snapshot.inputs
        if (issue := check_input(dependency, context)) is not None
    )
    if issues:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Snapshot dependencies have changed.",
                "issues": [issue.model_dump(exclude_none=True) for issue in issues],
            },
        )
    pipeline = _parse_pipeline(snapshot.definition, registry)
    return StartedRun(
        run_id=supervisor.start(
            pipeline,
            project_id=project_id,
            pipeline_id=pipeline_id,
            snapshot=snapshot,
            expected_inputs=snapshot.inputs,
        ),
        status=RunStatus.PENDING,
    )


@router.get("/runs/{run_id}/artifacts")
def list_run_artifacts(run_id: str, supervisor: SupervisorDep) -> list[ArtifactInfo]:
    """List the artifacts produced by this run."""
    artifacts = supervisor.store.artifacts(run_id)
    if artifacts is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return artifacts


@router.get("/runs/{run_id}/stream")
async def stream_run(
    run_id: str,
    request: Request,
    supervisor: SupervisorDep,
    after: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    """Stream a run's events as they are written, then close.

    This is ``text/event-stream``. Each message is one stored event, sent with
    its database row id both as the SSE ``id`` and as a ``seq`` field. A client
    that reconnects resumes from the ``Last-Event-ID`` header that
    ``EventSource`` sends, or from ``?after=<id>``; either way it receives only
    what it has not seen. A ``snapshot`` message carries the latest run record
    (status, blocks, timings) so a client can paint state without re-fetching.
    The stream ends once the run reaches a terminal status. The worker writes
    events to SQLite from another process, so tailing the table is the only way
    to see them; the polls here are short and indexed.
    """
    store = supervisor.store
    if supervisor.get(run_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    resume = after
    header = request.headers.get("last-event-id")
    if header is not None and header.isdigit():
        resume = max(resume, int(header))

    async def event_source() -> AsyncIterator[bytes]:
        cursor = resume
        last_snapshot: str | None = None
        yield _sse_message("run", {"run_id": run_id, "resumed_after": cursor})
        while True:
            record = supervisor.get(run_id)
            if record is None:
                return
            batch = await anyio.to_thread.run_sync(store.events_after, run_id, cursor)
            for event_id, event in batch:
                cursor = event_id
                payload = {**event.model_dump(mode="json"), "seq": event_id}
                yield _sse_message("event", payload, event_id=event_id)
            snapshot = _detail(record).model_dump(mode="json")
            encoded = json.dumps(snapshot, sort_keys=True)
            if encoded != last_snapshot:
                last_snapshot = encoded
                yield _sse_message("snapshot", snapshot)
            if record.status in _TERMINAL:
                return
            if await request.is_disconnected():
                return
            await asyncio.sleep(_POLL_SECONDS)

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse_message(event: str, data: dict[str, Any], *, event_id: int | None = None) -> bytes:
    """Encode one server-sent event."""
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'))}")
    return ("\n".join(lines) + "\n\n").encode()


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
