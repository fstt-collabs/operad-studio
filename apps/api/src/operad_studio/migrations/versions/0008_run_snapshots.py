"""Store the definition and block versions used by a run."""

import sqlalchemy as sa
from alembic import op

revision = "0008_run_snapshots"
down_revision = "0007_run_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline_runs", sa.Column("snapshot", sa.JSON(), nullable=True))
    op.create_table(
        "run_snapshot_inputs",
        sa.Column(
            "run_id",
            sa.String(32),
            sa.ForeignKey("pipeline_runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(), primary_key=True),
        sa.Column("input_id", sa.String(), primary_key=True),
        sa.Column("block", sa.String(), nullable=False),
        sa.Column("checksum", sa.String(64)),
    )


def downgrade() -> None:
    op.drop_table("run_snapshot_inputs")
    op.drop_column("pipeline_runs", "snapshot")
