import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from fastapi import status as http

from app.models import ConversationStatus
from app.repositories import conversations
from app.routers.deps import SessionsDep, UserDep
from app.schemas.panel import ConversationDetail, ConversationItem, ConversationPage, MessageItem

router = APIRouter(prefix="/api/conversations", tags=["painel: conversas"])

PAGE_SIZE = 30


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
