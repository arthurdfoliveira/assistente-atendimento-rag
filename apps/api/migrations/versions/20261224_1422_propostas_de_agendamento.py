"""propostas de agendamento

Revision ID: ad7ee4cc875f
Revises: 5cef06dc6af8
Create Date: 2026-12-24 14:22:48.767355
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ad7ee4cc875f"
down_revision: str | None = "5cef06dc6af8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "booking_proposals",
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("external_chat_id", sa.String(length=100), nullable=False),
        sa.Column(
            "action",
            sa.Enum(
                "book",
                "cancel",
                name="action",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("customer_name", sa.String(length=200), nullable=False),
        sa.Column("proposed_in", sa.String(length=250), nullable=False),
        sa.Column("confirmed_in", sa.String(length=250), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["slot_id"],
            ["slots.id"],
            name=op.f("fk_booking_proposals_slot_id_slots"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["tenants.id"], name=op.f("fk_booking_proposals_tenant_id_tenants")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_booking_proposals")),
        sa.UniqueConstraint(
            "tenant_id",
            "channel",
            "external_chat_id",
            name=op.f("uq_booking_proposals_tenant_id_channel_external_chat_id"),
        ),
    )


def downgrade() -> None:
    op.drop_table("booking_proposals")
