"""Base e colunas comuns a todos os modelos."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Nomes previsíveis para as restrições. Sem isso o Postgres inventa os nomes, e
# uma migration futura não sabe o que remover.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    # datetime sempre vira TIMESTAMPTZ: data sem fuso é ambígua
    type_annotation_map = {datetime: DateTime(timezone=True)}  # noqa: RUF012


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TenantMixin:
    """Toda tabela de negócio pertence a um tenant, mesmo com um só em uso."""

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))


def text_enum(enum: type[StrEnum], name: str) -> Enum:
    """Enum guardado como texto com CHECK.

    O ENUM nativo do Postgres é mais chato de alterar em migrations futuras.
    """
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        # Grava o valor ("bot"), não o nome do membro ("BOT")
        values_callable=lambda members: [member.value for member in members],
    )
