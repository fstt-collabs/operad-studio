"""data file metadata schema

Revision ID: 0005_data_file_schema
Revises: 0004_pipeline_schema
Create Date: 2026-11-22

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_data_file_schema"
down_revision: str | None = "0004_pipeline_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "data_files",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("path", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uq_data_files_project_name"),
    )
    with op.batch_alter_table("data_files") as batch_op:
        batch_op.create_index("ix_data_files_project_id", ["project_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("data_files") as batch_op:
        batch_op.drop_index("ix_data_files_project_id")
    op.drop_table("data_files")
