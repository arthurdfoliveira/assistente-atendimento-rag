"""Leva um arquivo até o banco: texto, trechos, embeddings, gravação."""

import asyncio
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from app.models import Document, DocumentStatus
from app.rag.chunking import CHUNKER_VERSION, find_title, split_text
from app.rag.embeddings import Embedder
from app.rag.extraction import extract_text
from app.repositories import documents

EmbeddedChunk = tuple[str, list[float]]


@dataclass(frozen=True)
class IngestResult:
    filename: str
    status: Literal["created", "updated", "unchanged"]
    chunks: int = 0


def fingerprint(embedding_model: str, data: bytes) -> str:
    """Identifica o conteúdo e como ele foi processado.

    Inclui o modelo e a versão da divisão: se um deles mudar, o mesmo arquivo precisa
    ser processado de novo. Embeddings de modelos diferentes não se comparam, e
    misturá-los estragaria a busca sem dar erro.
    """
    recipe = f"{embedding_model}|{CHUNKER_VERSION}|".encode()
    return hashlib.sha256(recipe + data).hexdigest()


class DocumentIngestor:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> None:
        self._sessions = sessions
        self._embedder = embedder

    async def ingest(self, tenant_id: uuid.UUID, filename: str, data: bytes) -> IngestResult:
        """Pode rodar várias vezes: arquivo igual é pulado, alterado substitui o anterior."""
        content_hash = fingerprint(self._embedder.name, data)
        async with self._sessions.begin() as session:
            existing = await documents.find_by_hash(session, tenant_id, content_hash)
            if existing is not None and existing.status is DocumentStatus.READY:
                return IngestResult(filename, "unchanged")
            if existing is not None:
                await session.delete(existing)  # um envio que ficou pela metade

        title, chunks = await self._process(filename, data)

        document = Document(
            tenant_id=tenant_id, title=title, filename=filename, content_hash=content_hash
        )
        # Troca em uma transação só: quem busca vê a versão antiga ou a nova inteira
        async with self._sessions.begin() as session:
            replaced = await documents.delete_by_filename(session, tenant_id, filename)
            await documents.mark_ready(session, document, chunks)
        return IngestResult(filename, "updated" if replaced else "created", len(chunks))

    async def ingest_upload(self, document_id: uuid.UUID) -> None:
        """Processa um arquivo já guardado. A versão antiga atende até a nova ficar pronta."""
        async with self._sessions() as session:
            document = await session.get(Document, document_id, options=[undefer(Document.content)])
        # Apagado pelo painel, ou a mesma tarefa entregue de novo
        if document is None or document.content is None:
            return

        title, chunks = await self._process(document.filename, document.content)

        async with self._sessions.begin() as session:
            current = await session.get(Document, document_id, with_for_update=True)
            if current is None or current.status is DocumentStatus.READY:
                return
            current.title = title
            await documents.delete_by_filename(
                session, current.tenant_id, current.filename, keep=current.id
            )
            await documents.mark_ready(session, current, chunks)

    async def _process(self, filename: str, data: bytes) -> tuple[str, list[EmbeddedChunk]]:
        # O trabalho pesado fica fora da transação, para não prender uma conexão, e em
        # outra thread, para não travar o resto do processo.
        return await asyncio.to_thread(self._process_sync, filename, data)

    def _process_sync(self, filename: str, data: bytes) -> tuple[str, list[EmbeddedChunk]]:
        text = extract_text(filename, data)
        contents = split_text(text, self._embedder.count_tokens, self._embedder.max_tokens)
        title = find_title(text) or PurePath(filename).stem
        vectors = self._embedder.embed(contents)
        return title[:300], list(zip(contents, vectors, strict=True))
