"""Persist submission time for run history."""

import sqlalchemy as sa
from alembic import op

revision = "0009_run_created_at"
down_revision = "0008_run_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline_runs", sa.Column("created_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE pipeline_runs SET created_at = COALESCE(started_at, finished_at)")


def downgrade() -> None:
    op.drop_column("pipeline_runs", "created_at")
