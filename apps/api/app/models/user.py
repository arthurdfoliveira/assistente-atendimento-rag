from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin, TenantMixin


class User(IdMixin, TenantMixin, CreatedAtMixin, Base):
    """Quem usa o painel. Criado por comando: não há cadastro aberto."""

    __tablename__ = "users"

    # Único no sistema inteiro: o login não pergunta de qual negócio a pessoa é
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
