"""run and artifact metadata schema

Revision ID: 0002_run_schema
Revises: 0001_initial
Create Date: 2026-11-22

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_run_schema"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = sa.Enum(
    "pending",
    "running",
    "succeeded",
    "failed",
    "skipped",
    name="run_status",
    native_enum=False,
)


def upgrade() -> None:
    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("pipeline", sa.String(), nullable=False),
        sa.Column("status", _STATUS, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "artifact_metadata",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("block", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("artifact_metadata") as batch_op:
        batch_op.create_index("ix_artifact_metadata_run_id", ["run_id"], unique=False)

    op.create_table(
        "block_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=32), nullable=False),
        sa.Column("block", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("status", _STATUS, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outputs", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "block", name="uq_block_runs_run_block"),
    )
    with op.batch_alter_table("block_runs") as batch_op:
        batch_op.create_index("ix_block_runs_run_id", ["run_id"], unique=False)

    op.create_table(
        "run_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=32), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("block", sa.String(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("run_events") as batch_op:
        batch_op.create_index("ix_run_events_at", ["at"], unique=False)
        batch_op.create_index("ix_run_events_kind", ["kind"], unique=False)
        batch_op.create_index("ix_run_events_run_id", ["run_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("run_events") as batch_op:
        batch_op.drop_index("ix_run_events_run_id")
        batch_op.drop_index("ix_run_events_kind")
        batch_op.drop_index("ix_run_events_at")
    op.drop_table("run_events")

    with op.batch_alter_table("block_runs") as batch_op:
        batch_op.drop_index("ix_block_runs_run_id")
    op.drop_table("block_runs")

    with op.batch_alter_table("artifact_metadata") as batch_op:
        batch_op.drop_index("ix_artifact_metadata_run_id")
    op.drop_table("artifact_metadata")

    op.drop_table("pipeline_runs")
