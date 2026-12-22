"""mensagens processadas

Revision ID: a983cb8a3511
Revises: fedc3afb81d0
Create Date: 2026-12-22 18:47:03.139399
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a983cb8a3511"
down_revision: str | None = "fedc3afb81d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "processed_at")
