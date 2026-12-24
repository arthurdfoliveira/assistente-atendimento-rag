"""Agendamento genérico: um recurso tem horários, e um horário tem reservas."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin, TenantMixin, text_enum


class BookingStatus(StrEnum):
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


class ProposalAction(StrEnum):
    BOOK = "book"
    CANCEL = "cancel"


class Resource(IdMixin, TenantMixin, CreatedAtMixin, Base):
    """O que se reserva: uma turma, um profissional, uma sala."""

    __tablename__ = "resources"
    __table_args__ = (
        UniqueConstraint("tenant_id", "type", "name"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
    )

    # Texto livre: os tipos vêm da configuração do negócio, não do código
    type: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    capacity: Mapped[int]
    # `metadata` é nome reservado no SQLAlchemy
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Slot(IdMixin, TenantMixin, CreatedAtMixin, Base):
    """Um horário concreto de um recurso."""

    __tablename__ = "slots"
    __table_args__ = (
        UniqueConstraint("resource_id", "starts_at"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        Index(None, "tenant_id", "starts_at"),
    )

    resource_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]


class Booking(IdMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "bookings"
    __table_args__ = (
        # Parcial: quem cancelou pode reservar o mesmo horário de novo
        Index(
            "uq_bookings_active_customer",
            "slot_id",
            "channel",
            "external_chat_id",
            unique=True,
            postgresql_where=text("status = 'confirmed'"),
        ),
        Index(None, "tenant_id", "status"),
    )

    # Sem CASCADE: apagar um horário que tem reserva é erro, não limpeza
    slot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("slots.id"))
    # A conversa pode ser apagada pela retenção da demo; a reserva continua
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    # Quem reservou. Fica aqui, e não só na conversa, porque o mesmo cliente
    # pode ter várias conversas.
    channel: Mapped[str] = mapped_column(String(20))
    external_chat_id: Mapped[str] = mapped_column(String(100))
    customer_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[BookingStatus] = mapped_column(
        text_enum(BookingStatus, "status"), server_default=BookingStatus.CONFIRMED.value
    )


class BookingProposal(IdMixin, TenantMixin, CreatedAtMixin, Base):
    """O que o bot propôs e o cliente ainda precisa confirmar.

    Uma por cliente: a mais nova substitui a anterior. Não segura a vaga.
    """

    __tablename__ = "booking_proposals"
    __table_args__ = (UniqueConstraint("tenant_id", "channel", "external_chat_id"),)

    channel: Mapped[str] = mapped_column(String(20))
    external_chat_id: Mapped[str] = mapped_column(String(100))
    action: Mapped[ProposalAction] = mapped_column(text_enum(ProposalAction, "action"))
    slot_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("slots.id", ondelete="CASCADE"))
    customer_name: Mapped[str] = mapped_column(String(200))
    # Em qual mensagem do cliente foi proposta e em qual foi confirmada. Impedem
    # propor e confirmar de uma vez, e deixam repetir a mesma confirmação sem efeito.
    proposed_in: Mapped[str] = mapped_column(String(250))
    confirmed_in: Mapped[str | None] = mapped_column(String(250))
