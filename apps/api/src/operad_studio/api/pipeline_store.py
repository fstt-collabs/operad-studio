"""Store pipeline definitions in the application database."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from operad_studio.api.db import SessionLocal
from operad_studio.api.errors import UnknownProjectError
from operad_studio.api.models import Pipeline, Project
from operad_studio.api.schemas import PipelineDetail, PipelineInfo
from operad_studio.api.timestamps import as_utc
from operad_studio.blocks import BlockRegistry
from operad_studio.blocks.registry import UnknownBlockError
from operad_studio.pipelines.models import PipelineDefinition


class DuplicatePipelineNameError(Exception):
    """Raised when a project already has a pipeline with the same name."""


class InvalidStoredDefinitionError(Exception):
    """Raised when a stored definition no longer validates as a pipeline."""


class StalePipelineRevisionError(Exception):
    """The definition changed since the caller read it."""


class PipelineStore:
    """Persist pipeline definitions and read them back for execution.

    Each call opens a fresh session from the shared engine. A store holds no
    state of its own; ``session_factory`` is injectable for tests.
    """

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        *,
        registry: BlockRegistry | None = None,
    ) -> None:
        self._sessions = session_factory
        self._registry = registry

    def create(self, project_id: str, name: str, definition: PipelineDefinition) -> PipelineDetail:
        """Store a new pipeline for an existing project."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("pipeline name cannot be blank")
        now = datetime.now(UTC)
        row = Pipeline(
            id=uuid4().hex,
            project_id=project_id,
            name=stripped,
            definition=self._record_versions(definition).model_dump(mode="json"),
            created_at=now,
            updated_at=now,
        )
        with self._sessions() as session:
            if session.get(Project, project_id) is None:
                raise UnknownProjectError(project_id)
            session.add(row)
            try:
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise DuplicatePipelineNameError(stripped) from error
        return self._detail(row)

    def list(
        self, project_id: str, *, limit: int | None = None, offset: int = 0
    ) -> list[PipelineInfo]:
        """Return a project's pipelines oldest first."""
        with self._sessions() as session:
            if session.get(Project, project_id) is None:
                raise UnknownProjectError(project_id)
            rows = session.scalars(
                select(Pipeline)
                .options(defer(Pipeline.definition))
                .where(Pipeline.project_id == project_id)
                .order_by(Pipeline.created_at, Pipeline.id)
                .offset(offset)
                .limit(limit)
            ).all()
            return [
                PipelineInfo(
                    id=row.id,
                    project_id=row.project_id,
                    name=row.name,
                    created_at=as_utc(row.created_at),
                    updated_at=as_utc(row.updated_at),
                )
                for row in rows
            ]

    def get(self, pipeline_id: str) -> PipelineDetail | None:
        """Return a stored pipeline with its parsed definition, or ``None``."""
        with self._sessions() as session:
            row = session.get(Pipeline, pipeline_id)
            return self._detail(row) if row is not None else None

    def update(
        self,
        pipeline_id: str,
        name: str,
        definition: PipelineDefinition,
        *,
        expected_updated_at: datetime | None = None,
    ) -> PipelineDetail | None:
        """Replace a stored pipeline's name and definition."""
        stripped = name.strip()
        if not stripped:
            raise ValueError("pipeline name cannot be blank")
        with self._sessions() as session:
            statement = update(Pipeline).where(Pipeline.id == pipeline_id)
            if expected_updated_at is not None:
                statement = statement.where(
                    Pipeline.updated_at == expected_updated_at.astimezone(UTC)
                )
            previous = session.scalar(
                select(Pipeline.definition).where(Pipeline.id == pipeline_id)
            )
            try:
                row = session.scalars(
                    statement.values(
                        name=stripped,
                        definition=self._record_versions(definition, previous).model_dump(
                            mode="json"
                        ),
                        updated_at=datetime.now(UTC),
                    ).returning(Pipeline)
                ).one_or_none()
                if row is None:
                    if (
                        expected_updated_at is not None
                        and session.get(Pipeline, pipeline_id) is not None
                    ):
                        raise StalePipelineRevisionError(pipeline_id)
                    return None
                session.commit()
            except IntegrityError as error:
                session.rollback()
                raise DuplicatePipelineNameError(stripped) from error
        return self._detail(row)

    def delete(self, pipeline_id: str) -> bool:
        """Delete a stored pipeline, returning whether it existed."""
        with self._sessions() as session:
            row = session.get(Pipeline, pipeline_id)
            if row is None:
                return False
            session.delete(row)
            session.commit()
        return True

    def _record_versions(
        self,
        definition: PipelineDefinition,
        previous: dict[str, Any] | None = None,
    ) -> PipelineDefinition:
        if self._registry is None:
            return definition
        old_blocks: dict[tuple[str, str], str | None] = {}
        stored = previous.get("blocks") if isinstance(previous, dict) else None
        if isinstance(stored, list):
            for item in stored:
                if isinstance(item, dict):
                    instance_id = item.get("id")
                    block_id = item.get("block")
                    version = item.get("block_version")
                    if isinstance(instance_id, str) and isinstance(block_id, str):
                        old_blocks[instance_id, block_id] = (
                            version if isinstance(version, str) else None
                        )
        blocks = []
        for block in definition.blocks:
            key = (block.id, block.block)
            if "block_version" in block.model_fields_set:
                version = block.block_version
            elif key in old_blocks:
                version = old_blocks[key]
            else:
                try:
                    version = self._registry.get(block.block).version
                except UnknownBlockError:
                    version = None
            blocks.append(block.model_copy(update={"block_version": version}))
        return definition.model_copy(update={"blocks": tuple(blocks)})

    @staticmethod
    def _detail(row: Pipeline) -> PipelineDetail:
        try:
            definition = PipelineDefinition.model_validate(row.definition)
        except ValidationError as error:
            raise InvalidStoredDefinitionError(row.id) from error
        return PipelineDetail(
            id=row.id,
            project_id=row.project_id,
            name=row.name,
            created_at=as_utc(row.created_at),
            updated_at=as_utc(row.updated_at),
            definition=definition,
        )
