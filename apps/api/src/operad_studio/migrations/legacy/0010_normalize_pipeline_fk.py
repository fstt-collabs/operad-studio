"""Normalize the inline SQLite foreign key before adopting the baseline."""

from alembic import op

revision = "0010_normalize_pipeline_fk"
down_revision = "0009_run_created_at"
branch_labels = None
depends_on = None

_FK_NAME = "fk_pipeline_runs_pipeline_id_pipelines"


def upgrade() -> None:
    if op.get_context().dialect.name != "sqlite":
        return

    with op.batch_alter_table(
        "pipeline_runs",
        naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"},
    ) as batch:
        batch.drop_constraint(_FK_NAME, type_="foreignkey")
        batch.create_foreign_key(
            _FK_NAME, "pipelines", ["pipeline_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    raise NotImplementedError("This revision is only used to adopt the new baseline")
