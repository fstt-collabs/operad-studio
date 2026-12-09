"""Read and write run records in the application database.

The tables were added in #11 but nothing wrote to them. ``RunStore`` bridges
the in-memory records from :mod:`operad_studio.runs` to those tables: a worker
thread persists each event in a short transaction together with the latest
snapshot of its run and blocks, so a reader can follow a run while it is still
in flight. A single store holds no state of its own; every method opens a fresh
session from the shared engine.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    BlockRun,
    PipelineRun,
    RunEventRecord,
    RunInputRow,
    RunSnapshotRow,
)
from operad_studio.api.pipeline_store import InvalidStoredDefinitionError
from operad_studio.api.schemas import ArtifactInfo, StartedRun
from operad_studio.api.timestamps import as_utc
from operad_studio.issues import ValidationIssue
from operad_studio.pipelines.models import PipelineDefinition
from operad_studio.runs.events import (
    BlockFailed,
    BlockSkipped,
    LogEmitted,
    RunEvent,
    RunFinished,
)
from operad_studio.runs.models import BlockRunRecord, LogEntry, RunRecord
from operad_studio.runs.recorder import RunObserver, RunRecorder
from operad_studio.runs.snapshots import InputKind, RunInput, RunSnapshot
from operad_studio.status import RunStatus

_INTERRUPTED = "Run interrupted by application restart"
_CANCELLED = "Run cancelled by user"
_EVENTS = TypeAdapter(RunEvent)


@dataclass(frozen=True)
class RunSubmission:
    key: str
    fingerprint: str


class RunRequestConflictError(Exception):
    """An existing request key refers to a different submission."""


def _event_row(event: RunEvent) -> RunEventRecord:
    """Build the database row for one run event."""
    return RunEventRecord(
        run_id=event.run_id,
        at=event.at,
        kind=event.kind,
        block=getattr(event, "block", None),
        payload=event.model_dump(mode="json"),
    )


def _parse_event(row: RunEventRecord) -> RunEvent:
    """Turn a stored event row back into its typed event."""
    payload: dict[str, Any] = dict(row.payload)
    payload.setdefault("run_id", row.run_id)
    payload.setdefault("at", row.at.isoformat())
    return _EVENTS.validate_python(payload)


def _to_record(
    run: PipelineRun,
    blocks: Iterable[BlockRun],
    events: Iterable[RunEventRecord],
) -> RunRecord:
    """Rebuild a run record, including logs and diagnostics from stored events."""
    typed = [_parse_event(event) for event in events]
    logs = tuple(
        LogEntry(at=event.at, message=event.message, block=event.block)
        for event in typed
        if isinstance(event, LogEmitted)
    )
    block_logs: dict[str, list[LogEntry]] = defaultdict(list)
    for entry in logs:
        if entry.block is not None:
            block_logs[entry.block].append(entry)
    block_issues = {event.block: event.issue for event in typed if isinstance(event, BlockFailed)}
    run_issue = next(
        (event.issue for event in reversed(typed) if isinstance(event, RunFinished)), None
    )
    return RunRecord(
        id=run.id,
        pipeline=run.pipeline,
        pipeline_id=run.pipeline_id,
        project_id=run.project_id,
        status=run.status,
        created_at=as_utc(run.created_at) if run.created_at else None,
        started_at=as_utc(run.started_at) if run.started_at else None,
        finished_at=as_utc(run.finished_at) if run.finished_at else None,
        artifacts_pinned=run.artifacts_pinned,
        issue=run_issue,
        blocks=tuple(
            BlockRunRecord(
                block=row.block,
                status=row.status,
                started_at=as_utc(row.started_at) if row.started_at else None,
                finished_at=as_utc(row.finished_at) if row.finished_at else None,
                outputs=row.outputs,
                error=row.error,
                issue=block_issues.get(row.block),
                logs=tuple(block_logs.get(row.block, ())),
            )
            for row in blocks
        ),
        logs=logs,
    )


class RunStore:
    """Persist and read runs, block records, and events in ``app.db``.

    ``session_factory`` is injectable so tests can point the store at the
    throwaway database configured in ``tests/conftest.py``.
    """

    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        self._sessions = session_factory
        self._write_lock = threading.Lock()

    def create_run(
        self,
        run_id: str,
        pipeline: str,
        blocks: Iterable[str],
        *,
        project_id: str | None = None,
        pipeline_id: str | None = None,
        snapshot: RunSnapshot | None = None,
        submission: RunSubmission | None = None,
    ) -> str:
        """Insert a pending run with one pending block row per block instance."""
        with self._sessions() as session:
            session.add(
                PipelineRun(
                    id=run_id,
                    project_id=project_id,
                    pipeline=pipeline,
                    pipeline_id=pipeline_id,
                    status=RunStatus.PENDING,
                    created_at=datetime.now(UTC),
                    request_key=submission.key if submission else None,
                    request_fingerprint=submission.fingerprint if submission else None,
                )
            )
            try:
                if snapshot is not None:
                    session.flush()
                    session.add(
                        RunSnapshotRow(
                            run_id=run_id,
                            definition=snapshot.definition.model_dump(mode="json"),
                            block_versions=snapshot.block_versions,
                        )
                    )
                for position, block in enumerate(blocks):
                    session.add(
                        BlockRun(
                            run_id=run_id,
                            block=block,
                            position=position,
                            status=RunStatus.PENDING,
                        )
                    )
                session.commit()
            except IntegrityError:
                session.rollback()
                if submission is not None and (existing := self.find_submission(submission)):
                    return existing.run_id
                raise
        return run_id

    def find_submission(self, submission: RunSubmission) -> StartedRun | None:
        with self._sessions() as session:
            row = session.execute(
                select(PipelineRun.id, PipelineRun.status, PipelineRun.request_fingerprint).where(
                    PipelineRun.request_key == submission.key
                )
            ).one_or_none()
            if row is None:
                return None
            run_id, status, fingerprint = row
            if fingerprint != submission.fingerprint:
                raise RunRequestConflictError
            return StartedRun(run_id=run_id, status=status)

    def get_snapshot(self, run_id: str) -> RunSnapshot | None:
        with self._sessions() as session:
            row = session.get(RunSnapshotRow, run_id)
            if row is None:
                return None
            inputs = session.scalars(
                select(RunInputRow)
                .where(RunInputRow.run_id == run_id)
                .order_by(RunInputRow.kind, RunInputRow.resource_id)
            )
            try:
                return RunSnapshot(
                    definition=PipelineDefinition.model_validate(row.definition),
                    block_versions=row.block_versions,
                    inputs=tuple(
                        RunInput.model_validate(
                            {
                                "kind": item.kind,
                                "id": item.resource_id,
                                "checksum": item.checksum,
                            }
                        )
                        for item in inputs
                    ),
                )
            except ValidationError as error:
                raise InvalidStoredDefinitionError(run_id) from error

    def input_recorder(
        self,
        run_id: str,
        expected: tuple[RunInput, ...] | None = None,
    ) -> Callable[[InputKind, str, str | None], None]:
        """Remember the first identity read, and enforce prior identities on replay."""
        prior = None if expected is None else {(item.kind, item.id): item for item in expected}
        seen: dict[tuple[str, str], RunInput] = {}

        def record(kind: InputKind, resource_id: str, checksum: str | None) -> None:
            item = RunInput(kind=kind, id=resource_id, checksum=checksum)
            key = item.kind, item.id
            if prior is not None and prior.get(key) != item:
                raise ValueError(f"{item.kind} {item.id!r} differs from the run snapshot")
            with self._write_lock:
                if key in seen:
                    if seen[key] != item:
                        raise ValueError(f"{item.kind} {item.id!r} changed during the run")
                    return
                with self._sessions() as session:
                    session.add(
                        RunInputRow(
                            run_id=run_id,
                            kind=item.kind,
                            resource_id=item.id,
                            checksum=item.checksum,
                        )
                    )
                    session.commit()
                seen[key] = item

        return record

    def observer(self, recorder: RunRecorder) -> RunObserver:
        """Return an observer that persists every event from ``recorder``."""

        def persist(event: RunEvent) -> None:
            self.persist(event, recorder.record)

        return persist

    def persist(self, event: RunEvent, record: RunRecord) -> None:
        """Write one event and update the run and blocks from ``record``.

        Parallel blocks can emit through several recorders at once. Serializing
        the writes in this process keeps SQLite from seeing competing writers
        and keeps each event paired with the snapshot it observed. A run that
        has already reached an outcome is left alone: a worker killed after a
        parent finalized it must not resurrect the run to ``RUNNING`` with a
        late event.
        """
        with self._write_lock, self._sessions() as session:
            run = session.get(PipelineRun, event.run_id)
            if run is None or run.status not in (RunStatus.PENDING, RunStatus.RUNNING):
                return
            session.add(_event_row(event))
            run.status = record.status
            run.started_at = record.started_at
            run.finished_at = record.finished_at
            for block in record.blocks:
                row = session.scalar(
                    select(BlockRun).where(
                        BlockRun.run_id == event.run_id, BlockRun.block == block.block
                    )
                )
                if row is None:
                    continue
                row.status = block.status
                row.started_at = block.started_at
                row.finished_at = block.finished_at
                row.outputs = block.outputs
                row.error = block.error
            session.commit()

    def get(self, run_id: str) -> RunRecord | None:
        """Return the stored record for one run, or ``None`` if it is unknown."""
        with self._sessions() as session:
            run = session.get(PipelineRun, run_id)
            if run is None:
                return None
            return _to_record(
                run,
                self._blocks(session, [run_id]).get(run_id, ()),
                self._events(session, [run_id]).get(run_id, ()),
            )

    def get_progress(self, run_id: str) -> RunRecord | None:
        """Read block progress and diagnostics without loading the log history."""
        with self._sessions() as session:
            run = session.get(PipelineRun, run_id)
            if run is None:
                return None
            diagnostics = session.scalars(
                select(RunEventRecord)
                .where(
                    RunEventRecord.run_id == run_id,
                    RunEventRecord.kind.in_(("block_failed", "run_finished")),
                )
                .order_by(RunEventRecord.id)
            )
            return _to_record(run, self._blocks(session, [run_id]).get(run_id, ()), diagnostics)

    def list(
        self, *, project_id: str | None = None, pipeline_id: str | None = None, limit: int = 100
    ) -> list[RunRecord]:
        """Return the most recently started runs, newest first.

        ``project_id`` restricts the result to one project's runs; ``None``
        keeps the global listing used by ``GET /api/runs``.
        """
        with self._sessions() as session:
            statement = select(PipelineRun)
            if project_id is not None:
                statement = statement.where(PipelineRun.project_id == project_id)
            if pipeline_id is not None:
                statement = statement.where(PipelineRun.pipeline_id == pipeline_id)
            runs = session.scalars(
                statement.order_by(
                    PipelineRun.created_at.desc().nulls_last(), PipelineRun.id
                ).limit(limit)
            ).all()
            ids = [run.id for run in runs]
            blocks = self._blocks(session, ids)
            events = self._events(session, ids)
            return [_to_record(run, blocks.get(run.id, ()), events.get(run.id, ())) for run in runs]

    def list_summaries(
        self,
        *,
        project_id: str | None = None,
        pipeline_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[RunRecord]:
        """Return run summaries newest first, without blocks or event history.

        Summary listings discard blocks, logs, and events, so they must not
        load or parse them: a log-heavy run would otherwise be re-parsed on
        every poll, and one corrupt event would break the whole listing.
        """
        with self._sessions() as session:
            statement = select(PipelineRun)
            if project_id is not None:
                statement = statement.where(PipelineRun.project_id == project_id)
            if pipeline_id is not None:
                statement = statement.where(PipelineRun.pipeline_id == pipeline_id)
            runs = session.scalars(
                statement.order_by(PipelineRun.created_at.desc().nulls_last(), PipelineRun.id)
                .offset(offset)
                .limit(limit)
            ).all()
            return [
                RunRecord(
                    id=run.id,
                    pipeline=run.pipeline,
                    pipeline_id=run.pipeline_id,
                    project_id=run.project_id,
                    status=run.status,
                    created_at=as_utc(run.created_at) if run.created_at else None,
                    started_at=as_utc(run.started_at) if run.started_at else None,
                    finished_at=as_utc(run.finished_at) if run.finished_at else None,
                    artifacts_pinned=run.artifacts_pinned,
                )
                for run in runs
            ]

    def completed_ids(self, pipeline_id: str, status: RunStatus) -> list[str]:
        """Return candidate run IDs without hydrating block output or event history."""
        with self._sessions() as session:
            return list(
                session.scalars(
                    select(PipelineRun.id)
                    .where(PipelineRun.pipeline_id == pipeline_id, PipelineRun.status == status)
                    .order_by(PipelineRun.created_at.asc().nulls_last(), PipelineRun.id)
                )
            )

    def artifacts(
        self, run_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[ArtifactInfo] | None:
        with self._sessions() as session:
            if session.get(PipelineRun, run_id) is None:
                return None
            rows = session.scalars(
                select(ArtifactMetadataRecord)
                .where(ArtifactMetadataRecord.run_id == run_id)
                .order_by(ArtifactMetadataRecord.block, ArtifactMetadataRecord.id)
                .offset(offset)
                .limit(limit)
            )
            return [ArtifactInfo.model_validate(row, from_attributes=True) for row in rows]

    def events(self, run_id: str) -> list[RunEvent]:
        """Return the events of one run in the order they were emitted."""
        with self._sessions() as session:
            rows = session.scalars(
                select(RunEventRecord)
                .where(RunEventRecord.run_id == run_id)
                .order_by(RunEventRecord.at, RunEventRecord.id)
            ).all()
            return [_parse_event(row) for row in rows]

    def events_after(
        self, run_id: str, after_id: int, *, limit: int | None = None, logs_only: bool = False
    ) -> list[tuple[int, RunEvent]]:
        """Return events of one run with a row id greater than ``after_id``.

        The database id is the append cursor: it increases with each event and
        never repeats, so a stream can ask only for what arrived since its last
        batch instead of re-reading the whole run.
        """
        with self._sessions() as session:
            statement = (
                select(RunEventRecord)
                .where(RunEventRecord.run_id == run_id, RunEventRecord.id > after_id)
                .order_by(RunEventRecord.id)
            )
            if logs_only:
                statement = statement.where(RunEventRecord.kind == "log")
            rows = session.scalars(statement.limit(limit)).all()
            return [(row.id, _parse_event(row)) for row in rows]

    def exists(self, run_id: str) -> bool:
        with self._sessions() as session:
            statement = select(PipelineRun.id).where(PipelineRun.id == run_id)
            return session.scalar(statement) is not None

    def last_event_id(self, run_id: str) -> int:
        """Return the highest stored event id for a run, or zero if none."""
        with self._sessions() as session:
            return int(
                session.scalar(
                    select(func.max(RunEventRecord.id)).where(RunEventRecord.run_id == run_id)
                )
                or 0
            )

    def recover_interrupted(self) -> list[str]:
        """Fail runs left pending or running by a previous process.

        A killed process cannot finish its run, so the parent finishes the rows
        on the next startup. Their ids are returned for logging.
        """
        at = datetime.now(UTC)
        recovered: list[str] = []
        with self._sessions() as session:
            runs = session.scalars(
                select(PipelineRun).where(
                    PipelineRun.status.in_([RunStatus.PENDING, RunStatus.RUNNING])
                )
            ).all()
            for run in runs:
                self._finalize(run, RunStatus.FAILED, _INTERRUPTED, at, session)
                recovered.append(run.id)
            session.commit()
        return recovered

    def finalize_cancelled(self, run_id: str) -> bool:
        """Finish a run whose worker was killed on cancellation.

        The child cannot run its own ``finally`` once terminated, so the parent
        writes the terminal status. Returns false if the run is unknown or has
        already reached an outcome.
        """
        return self.finalize(run_id, RunStatus.CANCELLED, _CANCELLED)

    def finalize_failed(self, run_id: str, error: str, *, log_message: str | None = None) -> bool:
        """Finish a run whose worker crashed without reporting a result."""
        issue = ValidationIssue(code="run_worker_failed", message=error)
        return self.finalize(run_id, RunStatus.FAILED, error, issue=issue, log_message=log_message)

    def finalize(
        self,
        run_id: str,
        status: RunStatus,
        error: str,
        *,
        issue: ValidationIssue | None = None,
        log_message: str | None = None,
    ) -> bool:
        """Set a terminal status for an unfinished run and its blocks.

        Shares the write lock with :meth:`persist` so a cancellation and a
        worker event cannot both claim the same run. Only the first finalizer
        writes events; later callers get ``False``.
        """
        with self._write_lock, self._sessions() as session:
            run = session.get(PipelineRun, run_id)
            if run is None or run.status not in (RunStatus.PENDING, RunStatus.RUNNING):
                return False
            self._finalize(
                run, status, error, datetime.now(UTC), session, issue=issue, log_message=log_message
            )
            session.commit()
            return True

    @staticmethod
    def _finalize(
        run: PipelineRun,
        status: RunStatus,
        error: str,
        at: datetime,
        session: Session,
        *,
        issue: ValidationIssue | None = None,
        log_message: str | None = None,
    ) -> None:
        """Apply one terminal outcome to a run row and its unfinished blocks."""
        run.status = status
        run.finished_at = at
        for block in run.blocks:
            if block.status is RunStatus.RUNNING:
                block.status = status
                block.finished_at = at
                block.error = error
                event: RunEvent = (
                    BlockFailed(run_id=run.id, at=at, block=block.block, error=error)
                    if status is RunStatus.FAILED
                    else BlockSkipped(run_id=run.id, at=at, block=block.block, reason=error)
                )
            elif block.status is RunStatus.PENDING:
                block.status = RunStatus.SKIPPED
                block.finished_at = at
                block.error = error
                event = BlockSkipped(run_id=run.id, at=at, block=block.block, reason=error)
            else:
                continue
            session.add(_event_row(event))
        session.add(_event_row(LogEmitted(run_id=run.id, at=at, message=log_message or error)))
        session.add(_event_row(RunFinished(run_id=run.id, at=at, status=status, issue=issue)))

    @staticmethod
    def _blocks(session: Session, run_ids: list[str]) -> dict[str, list[BlockRun]]:
        grouped: dict[str, list[BlockRun]] = defaultdict(list)
        if not run_ids:
            return grouped
        rows = session.scalars(
            select(BlockRun).where(BlockRun.run_id.in_(run_ids)).order_by(BlockRun.position)
        ).all()
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped

    @staticmethod
    def _events(session: Session, run_ids: list[str]) -> dict[str, list[RunEventRecord]]:
        grouped: dict[str, list[RunEventRecord]] = defaultdict(list)
        if not run_ids:
            return grouped
        rows = session.scalars(
            select(RunEventRecord)
            .where(RunEventRecord.run_id.in_(run_ids))
            .order_by(RunEventRecord.at, RunEventRecord.id)
        ).all()
        for row in rows:
            grouped[row.run_id].append(row)
        return grouped
