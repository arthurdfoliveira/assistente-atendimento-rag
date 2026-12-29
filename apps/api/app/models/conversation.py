import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin, TenantMixin, text_enum


class ConversationStatus(StrEnum):
    BOT = "bot"
    HUMAN = "human"  # o bot fica calado enquanto um atendente cuida
    CLOSED = "closed"


class MessageRole(StrEnum):
    CUSTOMER = "customer"
    BOT = "bot"
    HUMAN = "human"


class Conversation(IdMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # Índice parcial: só uma conversa aberta por chat, e quantas encerradas
        # quiser. Um UNIQUE comum impediria o cliente de voltar outro dia.
        Index(
            "uq_conversations_open_chat",
            "tenant_id",
            "channel",
            "external_chat_id",
            unique=True,
            postgresql_where=text("status <> 'closed'"),
        ),
        Index(None, "tenant_id", "status"),
    )

    channel: Mapped[str] = mapped_column(String(20))
    external_chat_id: Mapped[str] = mapped_column(String(100))
    customer_name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[ConversationStatus] = mapped_column(
        text_enum(ConversationStatus, "status"), server_default=ConversationStatus.BOT.value
    )


class Message(IdMixin, TenantMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        # Idempotência: o canal reenvia com o mesmo id, e a segunda gravação falha.
        # NULLs não colidem, então as respostas do bot (sem id externo) passam.
        UniqueConstraint("tenant_id", "channel", "external_id"),
        Index(None, "conversation_id", "created_at"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    channel: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[MessageRole] = mapped_column(text_enum(MessageRole, "role"))
    content: Mapped[str] = mapped_column(Text)
    # Qual LLM da cadeia respondeu (ADR 001, decisão 1)
    model: Mapped[str | None] = mapped_column(String(100))
    # Os trechos que embasaram a resposta do bot, para o atendente conferir. É uma cópia: o
    # documento pode mudar depois. Cada item tem title e content
    sources: Mapped[list[dict[str, str]] | None] = mapped_column(JSONB(none_as_null=True))
    # Só para mensagens do cliente: quando o bot terminou de tratá-la. Vazio quer
    # dizer que o worker caiu no meio, e uma nova tentativa ainda deve responder.
    processed_at: Mapped[datetime | None]
    # now() devolve o início da transação, igual para todas as mensagens gravadas
    # nela. clock_timestamp() é a hora real e preserva a ordem da conversa.
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())
