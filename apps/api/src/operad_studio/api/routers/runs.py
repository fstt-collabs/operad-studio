"""HTTP routes for starting and inspecting background pipeline runs."""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import IntegrityError

from operad_studio.api.data_file_store import DataFileIntegrityError, DataFileNotFoundError
from operad_studio.api.pagination import ListLimit, ListOffset
from operad_studio.api.pipeline_store import InvalidStoredDefinitionError, PipelineStore
from operad_studio.api.project_store import ProjectStore
from operad_studio.api.routers.artifacts import ArtifactStoreDep
from operad_studio.api.routers.data_files import DataFileStoreDep
from operad_studio.api.run_store import RunRequestConflictError, RunSubmission
from operad_studio.api.schemas import (
    ArtifactInfo,
    RunDetail,
    RunEventEntry,
    RunEventPage,
    RunSummary,
    StartedRun,
    StartRunRequest,
)
from operad_studio.artifacts.errors import ArtifactIntegrityError, ArtifactNotFoundError
from operad_studio.blocks import BlockRegistry, UnknownBlockError
from operad_studio.pipelines import (
    PipelineDefinition,
    PipelineDefinitionError,
    PipelineManager,
    RunStatus,
    WiredPipeline,
)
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


def _get_project_store(request: Request) -> ProjectStore:
    store: ProjectStore = request.app.state.project_store
    return store


def _get_block_registry(request: Request) -> BlockRegistry:
    registry: BlockRegistry = request.app.state.block_registry
    return registry


SupervisorDep = Annotated[RunSupervisor, Depends(_get_supervisor)]
PipelineStoreDep = Annotated[PipelineStore, Depends(_get_pipeline_store)]
ProjectStoreDep = Annotated[ProjectStore, Depends(_get_project_store)]
BlockRegistryDep = Annotated[BlockRegistry, Depends(_get_block_registry)]
SubmissionKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$"),
]


def _submission(key: str | None, operation: str, payload: object) -> RunSubmission | None:
    if key is None:
        return None
    canonical = json.dumps([operation, payload], sort_keys=True, separators=(",", ":"))
    return RunSubmission(key, hashlib.sha256(canonical.encode()).hexdigest())


def _existing_submission(
    supervisor: RunSupervisor, submission: RunSubmission | None
) -> StartedRun | None:
    if submission is None:
        return None
    try:
        return supervisor.store.find_submission(submission)
    except RunRequestConflictError as error:
        raise _submission_conflict() from error


def _submission_conflict() -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={
            "code": "request_key_conflict",
            "message": "This request key was already used for a different run submission.",
        },
    )


def _summary(record: RunRecord) -> RunSummary:
    return RunSummary(
        id=record.id,
        pipeline=record.pipeline,
        pipeline_id=record.pipeline_id,
        status=record.status,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        artifacts_pinned=record.artifacts_pinned,
    )


def _detail(record: RunRecord, *, events: tuple[RunEvent, ...] = ()) -> RunDetail:
    return RunDetail(
        id=record.id,
        pipeline=record.pipeline,
        pipeline_id=record.pipeline_id,
        status=record.status,
        created_at=record.created_at,
        started_at=record.started_at,
        finished_at=record.finished_at,
        artifacts_pinned=record.artifacts_pinned,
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
    projects: ProjectStoreDep,
    registry: BlockRegistryDep,
    request_key: SubmissionKey = None,
) -> StartedRun:
    """Validate a pipeline and start it in the background.

    A stored ``pipeline_id`` runs that definition and is linked to its project.
    An inline ``definition`` runs an unsaved draft without storing it; the
    optional ``project_id`` gives it access to that project's files and
    artifacts, matching what the same pipeline would see once saved.
    """
    submission = _submission(request_key, "start", body.model_dump(mode="json"))
    if existing := _existing_submission(supervisor, submission):
        return existing
    project_id: str | None = None
    pipeline_id = body.pipeline_id
    try:
        if body.pipeline_id is not None:
            stored = store.get(body.pipeline_id)
            if stored is None:
                raise HTTPException(
                    status_code=404, detail=f"unknown pipeline {body.pipeline_id!r}"
                )
            definition = stored.definition
            project_id = stored.project_id
        else:
            assert body.definition is not None
            definition = body.definition
            project_id = body.project_id
            if body.draft_pipeline_id is not None:
                stored = store.get(body.draft_pipeline_id)
                if stored is None or (project_id is not None and project_id != stored.project_id):
                    raise HTTPException(
                        status_code=404, detail="Draft pipeline not found in project"
                    )
                pipeline_id = stored.id
                project_id = stored.project_id
            elif project_id is not None and projects.get(project_id) is None:
                raise HTTPException(status_code=404, detail=f"unknown project {project_id!r}")
    except InvalidStoredDefinitionError as error:
        raise HTTPException(
            status_code=409, detail="stored pipeline definition is invalid"
        ) from error
    pipeline = _parse_definition(definition, registry)
    try:
        run_id = supervisor.start(
            pipeline,
            project_id=project_id,
            pipeline_id=pipeline_id,
            definition=definition,
            submission=submission,
        )
    except RunRequestConflictError as error:
        raise _submission_conflict() from error
    except IntegrityError as error:
        # The project or pipeline was deleted between the checks above and
        # persisting the run row.
        raise HTTPException(
            status_code=404, detail="unknown project or pipeline for this run"
        ) from error
    return _existing_submission(supervisor, submission) or StartedRun(
        run_id=run_id, status=RunStatus.PENDING
    )


def _parse_definition(definition: PipelineDefinition, registry: BlockRegistry) -> WiredPipeline:
    try:
        return PipelineManager(registry).parse(definition.model_dump(mode="json"))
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
    project_id: str | None = None,
    offset: ListOffset = 0,
) -> list[RunSummary]:
    """List runs, most recently submitted first."""
    return [
        _summary(record)
        for record in supervisor.store.list_summaries(
            limit=limit, pipeline_id=pipeline_id, project_id=project_id, offset=offset
        )
    ]


@router.get("/runs/{run_id}")
def get_run(run_id: str, supervisor: SupervisorDep) -> RunDetail:
    """Return a run's record, logs, and events."""
    record = supervisor.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return _detail(record, events=tuple(supervisor.store.events(run_id)))


@router.get("/runs/{run_id}/progress")
def get_run_progress(run_id: str, supervisor: SupervisorDep) -> RunDetail:
    record = supervisor.store.get_progress(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return _detail(record)


@router.get("/runs/{run_id}/events")
def get_run_events(
    run_id: str,
    supervisor: SupervisorDep,
    after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    logs_only: bool = False,
) -> RunEventPage:
    store = supervisor.store
    if not store.exists(run_id):
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    batch = store.events_after(run_id, after, limit=limit + 1, logs_only=logs_only)
    items = [RunEventEntry(seq=seq, event=event) for seq, event in batch[:limit]]
    return RunEventPage(
        items=items,
        next_cursor=items[-1].seq if items else after,
        has_more=len(batch) > limit,
    )


@router.get("/runs/{run_id}/snapshot")
def get_run_snapshot(run_id: str, supervisor: SupervisorDep) -> RunSnapshot:
    """Return the recorded definition, versions, and external inputs."""
    try:
        snapshot = supervisor.store.get_snapshot(run_id)
    except InvalidStoredDefinitionError as error:
        raise HTTPException(status_code=409, detail="stored run snapshot is invalid") from error
    if snapshot is None:
        raise HTTPException(status_code=404, detail="No snapshot was saved for this run")
    return snapshot


@router.post("/runs/{run_id}/rerun", status_code=status.HTTP_202_ACCEPTED)
def rerun_snapshot(
    run_id: str,
    supervisor: SupervisorDep,
    registry: BlockRegistryDep,
    files: DataFileStoreDep,
    artifacts: ArtifactStoreDep,
    request_key: SubmissionKey = None,
) -> StartedRun:
    """Start a new run from a recorded definition after checking its dependencies."""
    submission = _submission(request_key, "rerun", run_id)
    if existing := _existing_submission(supervisor, submission):
        return existing
    record = supervisor.get(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    if record.status not in _TERMINAL:
        raise HTTPException(
            status_code=409, detail="Wait for this run to finish before rerunning it"
        )
    snapshot = get_run_snapshot(run_id, supervisor)
    problems: list[str] = []
    for block in snapshot.definition.blocks:
        try:
            current = registry.get(block.block).version
        except UnknownBlockError:
            problems.append(f"Block {block.id!r} ({block.block}) is missing")
            continue
        version = snapshot.block_versions.get(block.id)
        if version is None:
            problems.append(f"Block {block.id!r} ({block.block}) has no recorded version")
        elif current != version:
            problems.append(
                f"Block {block.id!r} ({block.block}) changed from {version} to {current}"
            )
    for item in snapshot.inputs:
        name = "Data file" if item.kind == "data_file" else "Artifact"
        try:
            current_checksum = (
                files.verified_checksum(item.id, project_id=record.project_id)
                if item.kind == "data_file"
                else artifacts.verified_checksum(item.id)
            )
        except (DataFileNotFoundError, ArtifactNotFoundError):
            problems.append(f"{name} {item.id!r} is missing")
        except (DataFileIntegrityError, ArtifactIntegrityError):
            problems.append(f"{name} {item.id!r} has changed")
        except OSError as error:
            problems.append(f"{name} {item.id!r} could not be read: {error.strerror}")
        else:
            if current_checksum != item.checksum:
                problems.append(f"{name} {item.id!r} has changed")
    if problems:
        raise HTTPException(status_code=409, detail=". ".join(problems))
    pipeline = _parse_definition(snapshot.definition, registry)
    try:
        new_id = supervisor.start(
            pipeline,
            definition=snapshot.definition,
            project_id=record.project_id,
            pipeline_id=record.pipeline_id,
            expected_inputs=snapshot.inputs,
            submission=submission,
        )
    except RunRequestConflictError as error:
        raise _submission_conflict() from error
    return _existing_submission(supervisor, submission) or StartedRun(
        run_id=new_id, status=RunStatus.PENDING
    )


@router.get("/runs/{run_id}/artifacts")
def list_run_artifacts(
    run_id: str, supervisor: SupervisorDep, limit: ListLimit = None, offset: ListOffset = 0
) -> list[ArtifactInfo]:
    """List the artifacts produced by this run."""
    artifacts = supervisor.store.artifacts(run_id, limit=limit, offset=offset)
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
    if await anyio.to_thread.run_sync(supervisor.get, run_id) is None:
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
            record = await anyio.to_thread.run_sync(supervisor.get, run_id)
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
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    return _summary(record)
