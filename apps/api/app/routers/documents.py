import uuid

from fastapi import APIRouter, HTTPException, UploadFile, status

from app.models import Document
from app.queue.base import QueueUnavailableError
from app.rag.extraction import DocumentError
from app.repositories import documents
from app.routers.deps import QueueDep, SessionsDep, UserDep
from app.schemas.panel import DocumentItem
from app.services.documents import MAX_UPLOAD_BYTES, DuplicateDocumentError, receive_upload
from app.services.seeding import SEED_PREFIX

router = APIRouter(prefix="/api/documents", tags=["painel: documentos"])


def _to_item(document: Document, chunks: int) -> DocumentItem:
    managed = document.filename.startswith(SEED_PREFIX)
    return DocumentItem(
        id=document.id,
        title=document.title,
        filename=document.filename.removeprefix(SEED_PREFIX),
        status=document.status,
        error=document.error,
        chunks=chunks,
        created_at=document.created_at,
        managed=managed,
    )


@router.get("")
async def list_documents(user: UserDep, sessions: SessionsDep) -> list[DocumentItem]:
    async with sessions() as session:
        return [_to_item(*row) for row in await documents.list_all(session, user.tenant_id)]


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile, user: UserDep, sessions: SessionsDep, queue: QueueDep
) -> DocumentItem:
    # Um byte a mais que o limite já basta para saber que passou
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    try:
        async with sessions.begin() as session:
            document = await receive_upload(session, user.tenant_id, file.filename or "", data)
            await session.refresh(document)
    except DocumentError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    except DuplicateDocumentError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Este arquivo já foi enviado.") from None

    # Só depois do commit: o worker precisa encontrar o documento no banco
    try:
        await queue.enqueue_document(document.id)
    except QueueUnavailableError:
        async with sessions.begin() as session:
            if stored := await documents.get(session, user.tenant_id, document.id):
                await session.delete(stored)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Não foi possível processar agora. Tente de novo."
        ) from None
    return _to_item(document, chunks=0)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: uuid.UUID, user: UserDep, sessions: SessionsDep) -> None:
    async with sessions.begin() as session:
        document = await documents.get(session, user.tenant_id, document_id)
        if document is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Documento não encontrado")
        if document.filename.startswith(SEED_PREFIX):
            # O próximo `make seed` o traria de volta: apagar aqui enganaria a pessoa
            raise HTTPException(status.HTTP_409_CONFLICT, "Este documento vem da pasta seed/.")
        await session.delete(document)
