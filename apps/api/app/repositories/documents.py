import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chunk, Document, DocumentStatus


async def find_by_hash(
    session: AsyncSession, tenant_id: uuid.UUID, content_hash: str
) -> Document | None:
    query = select(Document).where(
        Document.tenant_id == tenant_id, Document.content_hash == content_hash
    )
    return (await session.scalars(query)).one_or_none()


async def delete_by_filename(
    session: AsyncSession, tenant_id: uuid.UUID, filename: str, keep: uuid.UUID | None = None
) -> bool:
    """Apaga o documento e, pelo CASCADE, seus trechos. Diz se havia algum.

    `keep` poupa a versão nova, quando ela já está gravada com o mesmo nome.
    """
    query = (
        delete(Document)
        .where(
            Document.tenant_id == tenant_id,
            Document.filename == filename,
            Document.id.is_distinct_from(keep),
        )
        .returning(Document.id)
    )
    return bool((await session.scalars(query)).all())


async def delete_missing(
    session: AsyncSession, tenant_id: uuid.UUID, prefix: str, keep: Collection[str]
) -> Sequence[str]:
    """Apaga os documentos sob `prefix` que não estão em `keep`."""
    query = (
        delete(Document)
        .where(
            Document.tenant_id == tenant_id,
            Document.filename.startswith(prefix, autoescape=True),
            Document.filename.not_in(keep),
        )
        .returning(Document.filename)
    )
    return (await session.scalars(query)).all()


async def mark_ready(
    session: AsyncSession, document: Document, chunks: Sequence[tuple[str, list[float]]]
) -> None:
    """Grava os trechos e libera o documento para a busca."""
    document.status = DocumentStatus.READY
    document.error = None
    document.content = None
    session.add(document)
    await session.flush()
    session.add_all(
        Chunk(
            tenant_id=document.tenant_id,
            document_id=document.id,
            position=position,
            content=content,
            embedding=embedding,
        )
        for position, (content, embedding) in enumerate(chunks)
    )


async def list_all(session: AsyncSession, tenant_id: uuid.UUID) -> Sequence[tuple[Document, int]]:
    """Os documentos e quantos trechos cada um tem."""
    query = (
        select(Document, func.count(Chunk.id))
        .outerjoin(Chunk, Chunk.document_id == Document.id)
        .where(Document.tenant_id == tenant_id)
        .group_by(Document.id)
        .order_by(Document.created_at.desc(), Document.filename)
    )
    return [(document, count) for document, count in (await session.execute(query)).all()]


async def get(
    session: AsyncSession, tenant_id: uuid.UUID, document_id: uuid.UUID
) -> Document | None:
    query = select(Document).where(Document.tenant_id == tenant_id, Document.id == document_id)
    return (await session.scalars(query)).one_or_none()
