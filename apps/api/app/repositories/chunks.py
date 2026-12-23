import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import ColumnElement, Select, Text, cast, func, literal, select
from sqlalchemy.dialects.postgresql import REGCONFIG, TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SEARCH_CONFIG, Chunk, Document, DocumentStatus


def _searchable(tenant_id: uuid.UUID) -> Select[uuid.UUID]:
    return (
        select(Chunk.id)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.tenant_id == tenant_id, Document.status == DocumentStatus.READY)
    )


async def rank_by_meaning(
    session: AsyncSession, tenant_id: uuid.UUID, embedding: Sequence[float], limit: int
) -> Sequence[uuid.UUID]:
    """Compara com todos os trechos, sem índice: exato, e rápido neste volume."""
    distance = Chunk.embedding.cosine_distance(embedding)
    return (
        await session.scalars(_searchable(tenant_id).order_by(distance, Chunk.id).limit(limit))
    ).all()


async def rank_by_words(
    session: AsyncSession, tenant_id: uuid.UUID, question: str, limit: int
) -> Sequence[uuid.UUID]:
    query = _any_word(question)
    # 1: divide a nota pelo tamanho do trecho, para os longos não ganharem sempre
    score = func.ts_rank_cd(Chunk.search_words, query, 1)
    statement = (
        _searchable(tenant_id)
        .where(Chunk.search_words.op("@@")(query))
        .order_by(score.desc(), Chunk.id)
        .limit(limit)
    )
    return (await session.scalars(statement)).all()


def _any_word(question: str) -> ColumnElement[str]:
    """Consulta que aceita qualquer uma das palavras.

    O plainto_tsquery exige todas ("quanto & custa & mensal"), e uma pergunta quase
    nunca tem só palavras do documento. Trocar E por OU deixa a nota decidir.
    """
    all_words = func.plainto_tsquery(cast(literal(SEARCH_CONFIG), REGCONFIG), question)
    any_word = func.replace(cast(all_words, Text), "&", "|")
    return cast(any_word, TSQUERY)


async def load(
    session: AsyncSession, chunk_ids: Collection[uuid.UUID]
) -> dict[uuid.UUID, tuple[Chunk, Document]]:
    query = (
        select(Chunk, Document)
        .join(Document, Document.id == Chunk.document_id)
        .where(Chunk.id.in_(chunk_ids))
    )
    return {chunk.id: (chunk, document) for chunk, document in (await session.execute(query)).all()}
