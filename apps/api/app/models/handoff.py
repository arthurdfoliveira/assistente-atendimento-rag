import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin, TenantMixin, text_enum


class HandoffReason(StrEnum):
    REQUESTED = "requested"  # pediu uma pessoa
    UPSET = "upset"  # irritado ou reclamando
    UNANSWERED = "unanswered"  # o bot não soube, e o cliente aceitou ajuda


class Handoff(IdMixin, TenantMixin, CreatedAtMixin, Base):
    """Um pedido de atendimento humano. É o alerta que aparece no painel."""

    __tablename__ = "handoffs"
    __table_args__ = (
        # Parcial: um pedido aberto por conversa, e quantos resolvidos quiser
        Index(
            "uq_handoffs_open_conversation",
            "conversation_id",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    reason: Mapped[HandoffReason] = mapped_column(text_enum(HandoffReason, "reason"))
    resolved_at: Mapped[datetime | None]
