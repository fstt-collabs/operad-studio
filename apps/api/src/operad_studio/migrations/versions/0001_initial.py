"""initial schema

This revision is intentionally empty. Domain tables land in later revisions as
models arrive in ``operad_studio.api.models`` and are picked up by ``env.py``.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-02

"""

from collections.abc import Sequence

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
