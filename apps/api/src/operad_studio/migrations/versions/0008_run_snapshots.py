"""Store the definition and block versions used by a run."""

import sqlalchemy as sa
from alembic import op

revision = "0008_run_snapshots"
down_revision = "0007_run_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline_runs", sa.Column("snapshot", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("pipeline_runs", "snapshot")
