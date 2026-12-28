"""O chat do site. É a única parte de /api aberta a quem não fez login.

A mensagem segue o caminho dos outros canais (fila, worker, banco), e a página pergunta
de tempos em tempos se há novidade (ADR 001, decisão 3).
"""

import hashlib
import logging
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, HTTPException, Response, status

from app.channels.base import IncomingMessage
from app.channels.web import WebChannel
from app.models import ConversationStatus, Message, MessageRole
from app.queue.base import QueueUnavailableError
from app.repositories import conversations, tenants
from app.routers.deps import QueueDep, SessionsDep, SettingsDep
from app.schemas.chat import ChatMessage, ChatQuestion, ChatState

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat do site"])

VISITOR_COOKIE = "visitor"
VISITOR_TTL = timedelta(days=7)
VISIBLE_MESSAGES = 100
# Depois disso, a resposta não vem mais: a página não pode mostrar "digitando" para sempre
MAX_WAIT = timedelta(minutes=2)

VisitorCookie = Annotated[str | None, Cookie(alias=VISITOR_COOKIE, max_length=100)]


def chat_id_of(visitor: str) -> str:
    """O banco guarda só o hash: quem o lesse não conseguiria entrar na conversa."""
    return hashlib.sha256(visitor.encode()).hexdigest()


@router.post("/messages", status_code=status.HTTP_202_ACCEPTED)
async def ask(
    question: ChatQuestion,
    response: Response,
    queue: QueueDep,
    settings: SettingsDep,
    visitor: VisitorCookie = None,
) -> None:
    # Um código impossível de adivinhar, e não o número da conversa: é ele que dá acesso
    visitor = visitor or secrets.token_urlsafe(32)
    chat_id = chat_id_of(visitor)
    message = IncomingMessage(
        channel=WebChannel.name,
        # Com o visitante junto, ninguém ocupa o id da mensagem de outra pessoa
        external_id=f"{chat_id[:32]}:{question.id}",
        chat_id=chat_id,
        sender_name=None,
        text=question.text,
    )
    try:
        await queue.enqueue(message)
    except QueueUnavailableError:
        logger.exception("fila indisponível: %s", message.key)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "O chat está fora do ar. Tente em instantes."
        ) from None

    response.set_cookie(
        VISITOR_COOKIE,
        visitor,
        max_age=int(VISITOR_TTL.total_seconds()),
        path="/api/chat",
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
    )


@router.get("")
async def read_chat(
    sessions: SessionsDep, settings: SettingsDep, visitor: VisitorCookie = None
) -> ChatState:
    async with sessions() as session:
        tenant = await tenants.find(session, settings.tenant_slug)
        if tenant is None or visitor is None:
            conversation = None
        else:
            conversation = await conversations.find_open(
                session, tenant.id, WebChannel.name, chat_id_of(visitor)
            )
        messages: Sequence[Message] = []
        if conversation is not None:
            messages = await conversations.history(session, conversation.id, VISIBLE_MESSAGES)
    oldest = datetime.now(UTC) - MAX_WAIT
    return ChatState(
        business=tenant.name if tenant else "",
        waiting=any(
            item.role is MessageRole.CUSTOMER
            and item.processed_at is None
            and item.created_at > oldest
            for item in messages
        ),
        with_human=conversation is not None and conversation.status is ConversationStatus.HUMAN,
        messages=[
            ChatMessage(
                id=_public_id(item), role=item.role, text=item.content, created_at=item.created_at
            )
            for item in messages
        ],
    )


def _public_id(message: Message) -> uuid.UUID:
    if message.role is MessageRole.CUSTOMER and message.external_id:
        return uuid.UUID(message.external_id.rpartition(":")[2])
    return message.id
