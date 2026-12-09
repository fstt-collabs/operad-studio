"""Project artifact pins and manual cleanup of old run outputs."""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from operad_studio.api.db import SessionLocal
from operad_studio.api.models import (
    ArtifactMetadataRecord,
    Pipeline,
    PipelineRun,
    Project,
    RunInputRow,
    RunSnapshotRow,
)
from operad_studio.api.schemas import ArtifactCleanupPreview, ArtifactInfo
from operad_studio.artifacts.store import ArtifactStore
from operad_studio.status import RunStatus

_LOG = logging.getLogger(__name__)


class ArtifactCleanupConflictError(Exception):
    """Cleanup cannot apply the confirmed preview."""


class ArtifactRetention:
    def __init__(
        self, artifacts: ArtifactStore, session_factory: Callable[[], Session] = SessionLocal
    ) -> None:
        self._artifacts = artifacts
        self._sessions = session_factory

    def list_project_artifacts(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[ArtifactInfo] | None:
        with self._sessions() as session:
            if session.get(Project, project_id) is None:
                return None
            rows = session.scalars(
                select(ArtifactMetadataRecord)
                .join(PipelineRun, ArtifactMetadataRecord.run_id == PipelineRun.id)
                .where(PipelineRun.project_id == project_id)
                .order_by(PipelineRun.started_at.desc().nulls_last(), ArtifactMetadataRecord.id)
                .offset(offset)
                .limit(limit)
            )
            return [ArtifactInfo.model_validate(row, from_attributes=True) for row in rows]

    def get_artifact(self, artifact_id: str, project_id: str | None = None) -> ArtifactInfo | None:
        with self._sessions() as session:
            statement = select(ArtifactMetadataRecord).where(
                ArtifactMetadataRecord.id == artifact_id
            )
            if project_id is not None:
                statement = statement.join(
                    PipelineRun, ArtifactMetadataRecord.run_id == PipelineRun.id
                ).where(PipelineRun.project_id == project_id)
            row = session.scalar(statement)
            return ArtifactInfo.model_validate(row, from_attributes=True) if row else None

    def pin_run(self, project_id: str, run_id: str, pinned: bool) -> bool:
        with self._sessions() as session:
            updated = session.scalar(
                update(PipelineRun)
                .where(PipelineRun.project_id == project_id, PipelineRun.id == run_id)
                .values(artifacts_pinned=pinned)
                .returning(PipelineRun.id)
            )
            session.commit()
            return updated is not None

    def pin_artifact(self, project_id: str, artifact_id: str, pinned: bool) -> bool:
        with self._sessions() as session:
            updated = session.scalar(
                update(ArtifactMetadataRecord)
                .where(
                    ArtifactMetadataRecord.id == artifact_id,
                    ArtifactMetadataRecord.pruned_at.is_(None),
                    ArtifactMetadataRecord.run_id.in_(
                        select(PipelineRun.id).where(PipelineRun.project_id == project_id)
                    ),
                )
                .values(pinned=pinned)
                .returning(ArtifactMetadataRecord.id)
            )
            session.commit()
            return updated is not None

    def preview(self, project_id: str, keep: int) -> ArtifactCleanupPreview | None:
        with self._sessions() as session:
            if session.get(Project, project_id) is None:
                return None
            return self._summary(project_id, keep, self._candidates(session, project_id, keep))

    def prune(self, project_id: str, keep: int, token: str) -> ArtifactCleanupPreview | None:
        with self._sessions() as session:
            # Recompute under a write lock so a concurrent pin, save, or run
            # submission cannot change what qualifies before the rows are marked.
            session.execute(text("BEGIN IMMEDIATE"))
            if session.get(Project, project_id) is None:
                return None
            active_run = session.scalar(
                select(PipelineRun.id)
                .where(PipelineRun.status.in_((RunStatus.PENDING, RunStatus.RUNNING)))
                .limit(1)
            )
            if active_run is not None:
                raise ArtifactCleanupConflictError("Wait for active runs to finish before cleanup.")
            candidates = self._candidates(session, project_id, keep)
            summary = self._summary(project_id, keep, candidates)
            if token != summary.token:
                raise ArtifactCleanupConflictError(
                    "Artifacts changed. Review a new cleanup preview."
                )
            now = datetime.now(UTC)
            for artifact in candidates:
                artifact.pruned_at = now
            session.commit()
        self.remove_pruned_files()
        return summary

    def is_pruned(self, artifact_id: str) -> bool:
        with self._sessions() as session:
            pruned_at = session.scalar(
                select(ArtifactMetadataRecord.pruned_at).where(
                    ArtifactMetadataRecord.id == artifact_id
                )
            )
            return pruned_at is not None

    def remove_pruned_files(self) -> None:
        """Retry deleting bytes if a previous cleanup was interrupted."""
        with self._sessions() as session:
            ids = list(
                session.scalars(
                    select(ArtifactMetadataRecord.id).where(
                        ArtifactMetadataRecord.pruned_at.is_not(None)
                    )
                )
            )
        for artifact_id in ids:
            try:
                self._artifacts.remove_files([artifact_id])
            except OSError:
                _LOG.warning("Could not remove pruned artifact %s", artifact_id, exc_info=True)

    @staticmethod
    def _candidates(session: Session, project_id: str, keep: int) -> list[ArtifactMetadataRecord]:
        runs = session.scalars(
            select(PipelineRun)
            .where(PipelineRun.project_id == project_id, PipelineRun.status == RunStatus.SUCCEEDED)
            .order_by(PipelineRun.created_at.desc().nulls_last(), PipelineRun.id)
        )
        latest: Counter[tuple[str, str]] = Counter()
        old_runs = set()
        for run in runs:
            key = ("pipeline", run.pipeline_id) if run.pipeline_id else ("unlinked", run.pipeline)
            latest[key] += 1
            if latest[key] > keep and not run.artifacts_pinned:
                old_runs.add(run.id)
        if not old_runs:
            return []

        artifacts = [
            artifact
            for artifact in session.scalars(
                select(ArtifactMetadataRecord)
                .join(PipelineRun, ArtifactMetadataRecord.run_id == PipelineRun.id)
                .where(
                    PipelineRun.project_id == project_id,
                    ArtifactMetadataRecord.pruned_at.is_(None),
                    ArtifactMetadataRecord.pinned.is_(False),
                )
            )
            if artifact.run_id in old_runs
        ]
        if not artifacts:
            return []

        # References can come from other projects. Snapshot definitions also
        # protect explicit inputs that an earlier run never got far enough to read.
        protected = set(
            session.scalars(select(RunInputRow.resource_id).where(RunInputRow.kind == "artifact"))
        )
        for statement in (select(Pipeline.definition), select(RunSnapshotRow.definition)):
            for definition in session.scalars(statement):
                for block in definition.get("blocks", ()):
                    artifact_id = block.get("config", {}).get("artifact_id")
                    if isinstance(artifact_id, str):
                        protected.add(artifact_id)
        return [artifact for artifact in artifacts if artifact.id not in protected]

    @staticmethod
    def _summary(
        project_id: str, keep: int, artifacts: list[ArtifactMetadataRecord]
    ) -> ArtifactCleanupPreview:
        manifest = json.dumps([project_id, keep, sorted(artifact.id for artifact in artifacts)])
        token = hashlib.sha256(manifest.encode())
        return ArtifactCleanupPreview(
            count=len(artifacts),
            bytes=sum(artifact.size for artifact in artifacts),
            token=token.hexdigest(),
        )
