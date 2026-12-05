"""Store run definitions, block versions, and external input identities."""

import sqlalchemy as sa
from alembic import op

revision = "0008_run_snapshots"
down_revision = "0007_run_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "run_snapshots",
        sa.Column(
            "run_id",
            sa.String(32),
            sa.ForeignKey("pipeline_runs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("definition", sa.JSON, nullable=False),
        sa.Column("block_versions", sa.JSON, nullable=False),
    )
    op.create_table(
        "run_inputs",
        sa.Column(
            "run_id",
            sa.String(32),
            sa.ForeignKey("run_snapshots.run_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String, primary_key=True),
        sa.Column("resource_id", sa.String, primary_key=True),
        sa.Column("checksum", sa.String(64)),
    )


def downgrade() -> None:
    op.drop_table("run_inputs")
    op.drop_table("run_snapshots")
