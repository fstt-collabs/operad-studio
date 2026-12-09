"""Create and list projects in the application database."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import delete, func, select, text, true
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from operad_studio.api.data_file_store import DataFileStore
from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    DataFile,
    Pipeline,
    PipelineRun,
    Project,
)
from operad_studio.api.schemas import (
    ArtifactInfo,
    DataFileInfo,
    PipelineInfo,
    ProjectContext,
    ProjectInfo,
    ProjectSummary,
    RunSummary,
)
from operad_studio.api.timestamps import as_utc
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.status import RunStatus


class DuplicateProjectNameError(Exception):
    """Raised when a project with the same name already exists."""


class ProjectHasActiveRunsError(Exception):
    """Raised when a project still has a pipeline run in progress."""


class ProjectStore:
    """Persist projects in ``app.db``.

    The store holds no state: each call opens a fresh session from the shared
    engine, so it can be used from request handlers and background work alike.
    ``session_factory`` is injectable for tests.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        *,
        data_files: DataFileStore | None = None,
        artifacts: ArtifactStore | None = None,
    ) -> None:
        self._sessions = session_factory
        self._data_files = data_files or DataFileStore(session_factory=session_factory)
        self._artifacts = artifacts or ArtifactStore(session_factory=session_factory)

    def create(self, name: str) -> ProjectInfo:
        """Insert a new project and return its stored metadata."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("project name cannot be blank")
        project = Project(id=uuid4().hex, name=stripped, created_at=datetime.now(UTC))
        with self._sessions() as session:
            session.add(project)
            try:
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise DuplicateProjectNameError(stripped) from error
        return ProjectInfo(id=project.id, name=project.name, created_at=as_utc(project.created_at))

    def get(self, project_id: str) -> ProjectInfo | None:
        """Return a project's stored metadata, or ``None`` if it is unknown."""
        with self._sessions() as session:
            row = session.get(Project, project_id)
            if row is None:
                return None
            return ProjectInfo(id=row.id, name=row.name, created_at=as_utc(row.created_at))

    def list(self, *, limit: int | None = None, offset: int = 0) -> list[ProjectSummary]:
        """Return projects oldest first, with counts and the latest activity.

        ``modified_at`` tracks changes to a project's contents; ``last_activity_at``
        also includes runs, so a project can be active without being modified.
        """
        with self._sessions() as session:
            rows = session.scalars(
                select(Project).order_by(Project.created_at, Project.id).offset(offset).limit(limit)
            ).all()
            if not rows:
                return []
            ids = [row.id for row in rows] if limit is not None or offset else None
            pipelines = {
                project_id: (count, updated_at)
                for project_id, count, updated_at in session.execute(
                    select(
                        Pipeline.project_id,
                        func.count(Pipeline.id),
                        func.max(Pipeline.updated_at),
                    )
                    .where(Pipeline.project_id.in_(ids) if ids is not None else true())
                    .group_by(Pipeline.project_id)
                )
            }
            files = {
                project_id: (count, created_at)
                for project_id, count, created_at in session.execute(
                    select(
                        DataFile.project_id,
                        func.count(DataFile.id),
                        func.max(DataFile.created_at),
                    )
                    .where(DataFile.project_id.in_(ids) if ids is not None else true())
                    .group_by(DataFile.project_id)
                )
            }
            runs = {
                project_id: (count, active_at)
                for project_id, count, active_at in session.execute(
                    select(
                        PipelineRun.project_id,
                        func.count(PipelineRun.id),
                        func.max(func.coalesce(PipelineRun.finished_at, PipelineRun.started_at)),
                    )
                    .where(PipelineRun.project_id.in_(ids) if ids is not None else true())
                    .group_by(PipelineRun.project_id)
                )
            }

            summaries: list[ProjectSummary] = []
            for row in rows:
                pipeline_count, pipeline_at = pipelines.get(row.id, (0, None))
                file_count, file_at = files.get(row.id, (0, None))
                run_count, run_at = runs.get(row.id, (0, None))
                created_at = as_utc(row.created_at)
                modified_at = created_at
                for value in (pipeline_at, file_at):
                    if value:
                        modified_at = max(modified_at, as_utc(value))
                last_activity_at = max(modified_at, as_utc(run_at)) if run_at else modified_at
                summaries.append(
                    ProjectSummary(
                        id=row.id,
                        name=row.name,
                        created_at=created_at,
                        pipeline_count=pipeline_count,
                        data_file_count=file_count,
                        run_count=run_count,
                        modified_at=modified_at,
                        last_activity_at=last_activity_at,
                    )
                )
            return summaries

    def rename(self, project_id: str, name: str) -> ProjectInfo | None:
        """Rename a project and return its updated metadata."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("project name cannot be blank")
        with self._sessions() as session:
            project = session.get(Project, project_id)
            if project is None:
                return None
            project.name = stripped
            try:
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise DuplicateProjectNameError(stripped) from error
        return ProjectInfo(id=project.id, name=project.name, created_at=as_utc(project.created_at))

    def delete(self, project_id: str) -> bool:
        """Delete a project, its files, and its stored artifacts."""
        with self._sessions() as session:
            session.execute(text("BEGIN IMMEDIATE"))
            project = session.get(Project, project_id)
            if project is None:
                return False
            active_run = session.scalar(
                select(PipelineRun.id)
                .where(
                    PipelineRun.project_id == project_id,
                    PipelineRun.status.in_((RunStatus.PENDING, RunStatus.RUNNING)),
                )
                .limit(1)
            )
            if active_run is not None:
                raise ProjectHasActiveRunsError(project_id)
            file_ids = list(
                session.scalars(select(DataFile.id).where(DataFile.project_id == project_id))
            )
            artifact_ids = list(
                session.scalars(
                    select(ArtifactMetadataRecord.id)
                    .join(PipelineRun, ArtifactMetadataRecord.run_id == PipelineRun.id)
                    .where(PipelineRun.project_id == project_id)
                )
            )
            if artifact_ids:
                session.execute(
                    delete(ArtifactMetadataRecord).where(
                        ArtifactMetadataRecord.id.in_(artifact_ids)
                    )
                )
            session.delete(project)
            session.commit()
        self._data_files.remove_project_bytes(project_id, file_ids)
        self._artifacts.remove_files(artifact_ids)
        return True

    def context(self, project_id: str) -> ProjectContext | None:
        """Return one project with everything needed to open its screen.

        Pipelines and data files come back oldest first, runs and their
        artifacts newest first. All four groups come from one session so a
        screen never mixes snapshots taken at different times.
        """
        with self._sessions() as session:
            project = session.get(Project, project_id)
            if project is None:
                return None

            pipelines = session.scalars(
                select(Pipeline)
                .where(Pipeline.project_id == project_id)
                .order_by(Pipeline.created_at, Pipeline.id)
            ).all()
            data_files = session.scalars(
                select(DataFile)
                .where(DataFile.project_id == project_id)
                .order_by(DataFile.created_at, DataFile.id)
            ).all()
            runs = session.scalars(
                select(PipelineRun)
                .where(PipelineRun.project_id == project_id)
                .order_by(PipelineRun.created_at.desc().nulls_last(), PipelineRun.id)
            ).all()
            artifacts = session.scalars(
                select(ArtifactMetadataRecord)
                .join(PipelineRun, ArtifactMetadataRecord.run_id == PipelineRun.id)
                .where(PipelineRun.project_id == project_id)
                .order_by(PipelineRun.started_at.desc(), ArtifactMetadataRecord.id)
            ).all()

            return ProjectContext(
                project=ProjectInfo(
                    id=project.id,
                    name=project.name,
                    created_at=as_utc(project.created_at),
                ),
                pipelines=[
                    PipelineInfo(
                        id=row.id,
                        project_id=row.project_id,
                        name=row.name,
                        created_at=as_utc(row.created_at),
                        updated_at=as_utc(row.updated_at),
                    )
                    for row in pipelines
                ],
                data_files=[
                    DataFileInfo(
                        id=row.id,
                        project_id=row.project_id,
                        name=row.name,
                        size=row.size,
                        checksum=row.checksum,
                        created_at=as_utc(row.created_at),
                    )
                    for row in data_files
                ],
                runs=[
                    RunSummary(
                        id=row.id,
                        pipeline=row.pipeline,
                        pipeline_id=row.pipeline_id,
                        status=row.status,
                        created_at=as_utc(row.created_at) if row.created_at else None,
                        started_at=as_utc(row.started_at) if row.started_at else None,
                        finished_at=as_utc(row.finished_at) if row.finished_at else None,
                        artifacts_pinned=row.artifacts_pinned,
                    )
                    for row in runs
                ],
                artifacts=[
                    ArtifactInfo(
                        id=row.id,
                        kind=row.kind,
                        size=row.size,
                        checksum=row.checksum,
                        block=row.block,
                        run_id=row.run_id,
                        filename=row.filename,
                        pinned=row.pinned,
                        pruned_at=as_utc(row.pruned_at) if row.pruned_at else None,
                    )
                    for row in artifacts
                ],
            )
