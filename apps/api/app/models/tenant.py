from typing import Any

from sqlalchemy import String, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin


class Tenant(IdMixin, CreatedAtMixin, Base):
    """O negócio atendido pelo assistente."""

    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(63), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    # Tom, fuso, horário do atendimento humano etc. Validado por schema Pydantic
    # antes de gravar (ADR 001, decisão 5).
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # O botão do painel que desliga o bot
    bot_enabled: Mapped[bool] = mapped_column(server_default=true())
