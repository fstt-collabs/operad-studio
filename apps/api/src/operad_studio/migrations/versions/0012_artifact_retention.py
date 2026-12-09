"""Track artifact pins and retain metadata for pruned outputs."""

import sqlalchemy as sa
from alembic import op

revision = "0012_artifact_retention"
down_revision = "0011_artifact_filename"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pipeline_runs",
        sa.Column("artifacts_pinned", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.add_column(
        "artifact_metadata",
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.add_column("artifact_metadata", sa.Column("pruned_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    with op.batch_alter_table("artifact_metadata") as table:
        table.drop_column("pruned_at")
        table.drop_column("pinned")
    with op.batch_alter_table("pipeline_runs") as table:
        table.drop_column("artifacts_pinned")
