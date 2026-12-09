"""Persist idempotency keys for run submissions."""

import sqlalchemy as sa
from alembic import op

revision = "0013_run_requests"
down_revision = "0012_artifact_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pipeline_runs", sa.Column("request_key", sa.String(128)))
    op.add_column("pipeline_runs", sa.Column("request_fingerprint", sa.String(64)))
    op.create_index("ix_pipeline_runs_request_key", "pipeline_runs", ["request_key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_pipeline_runs_request_key", table_name="pipeline_runs")
    op.drop_column("pipeline_runs", "request_fingerprint")
    op.drop_column("pipeline_runs", "request_key")
