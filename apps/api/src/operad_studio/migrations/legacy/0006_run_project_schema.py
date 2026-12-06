"""run project link schema

Revision ID: 0006_run_project_schema
Revises: 0005_data_file_schema
Create Date: 2026-11-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_run_project_schema"
down_revision: str | None = "0005_data_file_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pipeline_runs") as batch_op:
        batch_op.add_column(sa.Column("project_id", sa.String(length=32), nullable=True))
        batch_op.create_foreign_key(
            "fk_pipeline_runs_project_id", "projects", ["project_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.create_index("ix_pipeline_runs_project_id", ["project_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("pipeline_runs") as batch_op:
        batch_op.drop_index("ix_pipeline_runs_project_id")
        batch_op.drop_constraint("fk_pipeline_runs_project_id", type_="foreignkey")
        batch_op.drop_column("project_id")
