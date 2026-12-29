"""fontes da resposta

Revision ID: 3f1c7a92d4be
Revises: 672ffd33dd05
Create Date: 2026-12-29 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "3f1c7a92d4be"
down_revision: str | None = "672ffd33dd05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("sources", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "sources")
