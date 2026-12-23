"""busca por palavras

Revision ID: 5cef06dc6af8
Revises: a983cb8a3511
Create Date: 2026-12-23 12:46:22.255896
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5cef06dc6af8"
down_revision: str | None = "a983cb8a3511"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Escrito à mão: o autogenerate não enxerga extensões nem configurações de busca.
    # A configuração tira o acento antes de achar o radical, então "musculacao"
    # encontra "musculação".
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    op.execute("CREATE TEXT SEARCH CONFIGURATION portuguese_unaccent (COPY = portuguese)")
    op.execute(
        "ALTER TEXT SEARCH CONFIGURATION portuguese_unaccent"
        " ALTER MAPPING FOR hword, hword_part, word WITH unaccent, portuguese_stem"
    )
    op.add_column(
        "chunks",
        sa.Column(
            "search_words",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('portuguese_unaccent'::regconfig, content)", persisted=True),
            nullable=False,
        ),
    )
    op.create_index(
        op.f("ix_chunks_search_words"),
        "chunks",
        ["search_words"],
        unique=False,
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_chunks_search_words"), table_name="chunks", postgresql_using="gin")
    op.drop_column("chunks", "search_words")
    op.execute("DROP TEXT SEARCH CONFIGURATION portuguese_unaccent")
