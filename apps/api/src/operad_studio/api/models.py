"""Persistence models for projects, pipeline runs, and artifact metadata.

The run tables mirror the values the executor and artifact store already
produce: :class:`~operad_studio.runs.RunRecord`, its block records and events,
and :class:`~operad_studio.artifacts.ArtifactMetadata`. The in-memory records
and the artifact JSON files remain the source of truth for those values;
:class:`~operad_studio.api.run_store.RunStore` is the writer for run tables.
Projects are stored directly, since they have no in-memory counterpart yet.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from operad_studio.api.db import Base
from operad_studio.pipelines.models import RunStatus

RUN_STATUS = Enum(
    RunStatus,
    name="run_status",
    values_callable=lambda enum: [member.value for member in enum],
    native_enum=False,
)
"""Store status values as their ``RunStatus`` strings, including on SQLite."""


class Project(Base):
    """A named project that owns pipelines and data files."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    pipelines: Mapped[list[Pipeline]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    data_files: Mapped[list[DataFile]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    runs: Mapped[list[PipelineRun]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class DataFile(Base):
    """Metadata for one file owned by a project; bytes stay on disk."""

    __tablename__ = "data_files"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_data_files_project_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    path: Mapped[str] = mapped_column(String, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    project: Mapped[Project] = relationship(back_populates="data_files")


class Pipeline(Base):
    """A stored pipeline definition belonging to one project."""

    __tablename__ = "pipelines"
    __table_args__ = (UniqueConstraint("project_id", "name", name="uq_pipelines_project_name"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    project: Mapped[Project] = relationship(back_populates="pipelines")


class PipelineRun(Base):
    """One execution of a pipeline, as a row and its related progress records.

    ``project_id`` is nullable because a run can be started outside a stored
    project; runs started through the API are linked to the project that owns
    the pipeline.
    """

    __tablename__ = "pipeline_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    pipeline: Mapped[str] = mapped_column(String, nullable=False)
    pipeline_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipelines.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[RunStatus] = mapped_column(RUN_STATUS, nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    artifacts_pinned: Mapped[bool] = mapped_column(default=False, server_default="0")
    request_key: Mapped[str | None] = mapped_column(String(128), unique=True, index=True)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))

    project: Mapped[Project | None] = relationship(back_populates="runs")

    blocks: Mapped[list[BlockRun]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    events: Mapped[list[RunEventRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class RunSnapshotRow(Base):
    """The immutable definition and block versions captured before dispatch."""

    __tablename__ = "run_snapshots"

    run_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"), primary_key=True
    )
    definition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    block_versions: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)


class RunInputRow(Base):
    """An external resource accessed by a worker, grouped by identity."""

    __tablename__ = "run_inputs"

    run_id: Mapped[str] = mapped_column(
        ForeignKey("run_snapshots.run_id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String, primary_key=True)
    resource_id: Mapped[str] = mapped_column(String, primary_key=True)
    checksum: Mapped[str | None] = mapped_column(String(64))


class BlockRun(Base):
    """Observed outcome of one block instance within a pipeline run."""

    __tablename__ = "block_runs"
    __table_args__ = (UniqueConstraint("run_id", "block", name="uq_block_runs_run_block"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    block: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RunStatus] = mapped_column(RUN_STATUS, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outputs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text)

    run: Mapped[PipelineRun] = relationship(back_populates="blocks")


class RunEventRecord(Base):
    """One progress event, stored as a row plus its full event as JSON."""

    __tablename__ = "run_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    block: Mapped[str | None] = mapped_column(String)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    run: Mapped[PipelineRun] = relationship(back_populates="events")


class ArtifactMetadataRecord(Base):
    """Metadata persisted alongside an artifact, mirroring the store's JSON file.

    ``run_id`` links to a pipeline run when one exists. It is nullable because
    artifacts can be written before any run is persisted, as the artifact store
    does today.
    """

    __tablename__ = "artifact_metadata"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    block: Mapped[str] = mapped_column(String, nullable=False)
    filename: Mapped[str | None] = mapped_column(String)
    pinned: Mapped[bool] = mapped_column(default=False, server_default="0")
    pruned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="SET NULL"), index=True
    )
    run: Mapped[PipelineRun | None] = relationship()
