import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi import status as http

from app.models import ConversationStatus
from app.repositories import conversations
from app.routers.deps import ChannelsDep, SessionsDep, UserDep
from app.schemas.panel import (
    ConversationDetail,
    ConversationItem,
    ConversationPage,
    HumanReply,
    MessageItem,
)
from app.services.attendance import Attendance, AttendanceError

router = APIRouter(prefix="/api/conversations", tags=["painel: conversas"])

PAGE_SIZE = 30

HTTP_ERRORS = {
    "not_found": http.HTTP_404_NOT_FOUND,
    "conflict": http.HTTP_409_CONFLICT,
    "undelivered": http.HTTP_502_BAD_GATEWAY,
}


@router.get("")
async def list_conversations(
    user: UserDep,
    sessions: SessionsDep,
    status: ConversationStatus | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationPage:
    async with sessions() as session:
        # Pede uma a mais só para saber se existe próxima página
        rows = await conversations.list_page(
            session, user.tenant_id, status, limit=PAGE_SIZE + 1, offset=offset
        )
    items = [
        ConversationItem(
            id=conversation.id,
            channel=conversation.channel,
            customer_name=conversation.customer_name,
            status=conversation.status,
            last_message=content,
            last_message_at=sent_at,
        )
        for conversation, content, sent_at in rows[:PAGE_SIZE]
    ]
    return ConversationPage(items=items, has_more=len(rows) > PAGE_SIZE)


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, user: UserDep, sessions: SessionsDep
) -> ConversationDetail:
    async with sessions() as session:
        conversation = await conversations.get(session, user.tenant_id, conversation_id)
        if conversation is None:
            raise HTTPException(http.HTTP_404_NOT_FOUND, "Conversa não encontrada")
        messages = await conversations.history(session, conversation.id)
    return ConversationDetail(
        id=conversation.id,
        channel=conversation.channel,
        customer_name=conversation.customer_name,
        status=conversation.status,
        messages=[MessageItem.model_validate(message) for message in messages],
    )


@router.post("/{conversation_id}/messages", status_code=http.HTTP_201_CREATED)
async def send_message(
    conversation_id: uuid.UUID,
    reply: HumanReply,
    user: UserDep,
    sessions: SessionsDep,
    channels: ChannelsDep,
) -> MessageItem:
    """Responde ao cliente, pelo canal dele, e assume a conversa."""
    try:
        message = await Attendance(sessions, channels).reply(
            user.tenant_id, conversation_id, reply.id, reply.text
        )
    except AttendanceError as error:
        raise HTTPException(HTTP_ERRORS[error.kind], error.message) from None
    return MessageItem.model_validate(message)


@router.post("/{conversation_id}/finish", status_code=http.HTTP_204_NO_CONTENT)
async def finish_attendance(
    conversation_id: uuid.UUID, user: UserDep, sessions: SessionsDep, channels: ChannelsDep
) -> None:
    """Encerra o atendimento e devolve a conversa ao bot."""
    try:
        await Attendance(sessions, channels).finish(user.tenant_id, conversation_id)
    except AttendanceError as error:
        raise HTTPException(HTTP_ERRORS[error.kind], error.message) from None
