"""Record an optional download filename for artifacts."""

import sqlalchemy as sa
from alembic import op

revision = "0011_artifact_filename"
down_revision = "0010_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("artifact_metadata", sa.Column("filename", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("artifact_metadata") as table:
        table.drop_column("filename")
