"""Leva um arquivo até o banco: texto, trechos, embeddings, gravação."""

import asyncio
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Document
from app.rag.chunking import CHUNKER_VERSION, find_title, split_text
from app.rag.embeddings import Embedder
from app.rag.extraction import extract_text
from app.repositories import documents


@dataclass(frozen=True)
class IngestResult:
    filename: str
    status: Literal["created", "updated", "unchanged"]
    chunks: int = 0


class DocumentIngestor:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> None:
        self._sessions = sessions
        self._embedder = embedder

    async def ingest(self, tenant_id: uuid.UUID, filename: str, data: bytes) -> IngestResult:
        """Pode rodar várias vezes: arquivo igual é pulado, alterado substitui o anterior."""
        content_hash = self._fingerprint(data)
        async with self._sessions.begin() as session:
            if await documents.find_by_hash(session, tenant_id, content_hash):
                return IngestResult(filename, "unchanged")

        # O trabalho pesado fica fora da transação, para não prender uma conexão,
        # e em outra thread, para não travar o resto do processo.
        title, chunks = await asyncio.to_thread(self._process, filename, data)

        document = Document(
            tenant_id=tenant_id, title=title, filename=filename, content_hash=content_hash
        )
        # Troca em uma transação só: quem busca vê a versão antiga ou a nova inteira
        async with self._sessions.begin() as session:
            replaced = await documents.delete_by_filename(session, tenant_id, filename)
            await documents.add(session, document, chunks)
        return IngestResult(filename, "updated" if replaced else "created", len(chunks))

    def _fingerprint(self, data: bytes) -> str:
        # Inclui o modelo e a versão da divisão: se um deles mudar, o mesmo arquivo
        # precisa ser processado de novo. Embeddings de modelos diferentes não se
        # comparam, e misturá-los estragaria a busca sem dar erro.
        recipe = f"{self._embedder.name}|{CHUNKER_VERSION}|".encode()
        return hashlib.sha256(recipe + data).hexdigest()

    def _process(self, filename: str, data: bytes) -> tuple[str, list[tuple[str, list[float]]]]:
        text = extract_text(filename, data)
        contents = split_text(text, self._embedder.count_tokens, self._embedder.max_tokens)
        title = find_title(text) or PurePath(filename).stem
        vectors = self._embedder.embed(contents)
        return title[:300], list(zip(contents, vectors, strict=True))
