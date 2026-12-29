"""Documentos enviados pelo painel: conferir, guardar, processar."""

import logging
import uuid
from pathlib import PurePath

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Document, DocumentStatus
from app.rag.embeddings import LocalEmbedder
from app.rag.extraction import SUPPORTED_SUFFIXES, DocumentError
from app.rag.ingestion import DocumentIngestor, fingerprint
from app.repositories import documents

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_FILENAME = 200


class DuplicateDocumentError(Exception):
    """O mesmo conteúdo já está na base."""


async def receive_upload(
    session: AsyncSession, tenant_id: uuid.UUID, filename: str, data: bytes
) -> Document:
    """Guarda o arquivo como pendente. Quem processa é o worker."""
    # Só o nome, sem pastas: "seed/x.md" não pode se passar por um documento do seed
    name = PurePath(filename.replace("\\", "/")).name.strip()
    if not name or len(name) > MAX_FILENAME:
        raise DocumentError("Nome de arquivo inválido.")
    if PurePath(name).suffix.lower() not in SUPPORTED_SUFFIXES:
        raise DocumentError("Formato não aceito. Envie um arquivo PDF, .md ou .txt.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentError("O arquivo passa de 5 MB.")
    if not data.strip():
        raise DocumentError("O arquivo está vazio.")

    content_hash = fingerprint(LocalEmbedder.name, data)
    existing = await documents.find_by_hash(session, tenant_id, content_hash)
    if existing is not None:
        if existing.status is not DocumentStatus.FAILED:
            raise DuplicateDocumentError
        # Falhou antes: enviar de novo é pedir outra tentativa
        await session.delete(existing)
        await session.flush()

    document = Document(
        tenant_id=tenant_id,
        title=PurePath(name).stem,
        filename=name,
        content_hash=content_hash,
        status=DocumentStatus.PENDING,
        content=data,
    )
    session.add(document)
    await session.flush()
    return document


class DocumentProcessor:
    """O lado do worker: transforma o arquivo guardado em trechos com embedding."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], ingestor: DocumentIngestor
    ) -> None:
        self._sessions = sessions
        self._ingestor = ingestor

    async def process(self, document_id: uuid.UUID) -> None:
        """Nunca levanta erro: o resultado, bom ou ruim, fica no documento."""
        try:
            await self._ingestor.ingest_upload(document_id)
        except DocumentError as error:
            await self._fail(document_id, str(error))
        except Exception:
            logger.exception("falha ao processar o documento %s", document_id)
            await self._fail(document_id, "Não foi possível processar. Tente enviar de novo.")

    async def _fail(self, document_id: uuid.UUID, reason: str) -> None:
        async with self._sessions.begin() as session:
            document = await session.get(Document, document_id)
            if document is not None:
                document.status = DocumentStatus.FAILED
                document.error = reason
                document.content = None
