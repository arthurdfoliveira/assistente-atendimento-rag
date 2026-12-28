"""Base de conhecimento do RAG: documentos e seus trechos."""

import uuid
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, IdMixin, TenantMixin, text_enum

# Dimensão do paraphrase-multilingual-MiniLM-L12-v2 (ADR 001, decisão 4). Trocar
# de modelo exige migration nova e gerar todos os embeddings de novo.
EMBEDDING_DIM = 384

# Configuração de busca criada na migration: português, ignorando acentos
SEARCH_CONFIG = "portuguese_unaccent"


class DocumentStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class Document(IdMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "documents"
    # O hash identifica o conteúdo: reenviar o mesmo arquivo não duplica trechos
    __table_args__ = (UniqueConstraint("tenant_id", "content_hash"),)

    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(300))
    content_hash: Mapped[str] = mapped_column(String(64))  # SHA-256 em hexadecimal
    status: Mapped[DocumentStatus] = mapped_column(
        text_enum(DocumentStatus, "status"), server_default=DocumentStatus.PENDING.value
    )
    # Por que falhou, em palavras para quem enviou
    error: Mapped[str | None] = mapped_column(String(300))
    # O arquivo enviado, só até ser processado. Não é carregado nas listagens.
    content: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)


class Chunk(IdMixin, TenantMixin, CreatedAtMixin, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "position"),
        CheckConstraint("position >= 0", name="position_not_negative"),
        Index(None, "search_words", postgresql_using="gin"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    # As palavras do trecho, reduzidas ao radical. O próprio Postgres calcula, então
    # nunca fica diferente do conteúdo. Só serve para o WHERE: não é carregada.
    search_words: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(f"to_tsvector('{SEARCH_CONFIG}'::regconfig, content)", persisted=True),
        deferred=True,
    )
