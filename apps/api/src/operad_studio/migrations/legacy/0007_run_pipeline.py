"""Link persisted runs to saved pipelines."""

from alembic import op

revision = "0007_run_pipeline"
down_revision = "0006_run_project_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE pipeline_runs ADD COLUMN pipeline_id VARCHAR(32) "
        "REFERENCES pipelines(id) ON DELETE SET NULL"
    )
    op.create_index("ix_pipeline_runs_pipeline_id", "pipeline_runs", ["pipeline_id"])


def downgrade() -> None:
    op.drop_index("ix_pipeline_runs_pipeline_id", table_name="pipeline_runs")
    op.execute("ALTER TABLE pipeline_runs DROP COLUMN pipeline_id")
