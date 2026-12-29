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

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from redis.exceptions import RedisError

from app.channels.base import IncomingMessage
from app.channels.web import WebChannel
from app.core.config import Settings
from app.models import ConversationStatus, Message, MessageRole
from app.queue.base import QueueUnavailableError
from app.repositories import conversations, handoffs, tenants
from app.repositories.conversations import ConversationBusyError
from app.routers.deps import LimiterDep, QueueDep, SessionsDep, SettingsDep
from app.schemas.chat import ChatMessage, ChatQuestion, ChatState, OpenSlot
from app.services.openings import next_openings
from app.services.rate_limit import (
    RateLimitedError,
    Scope,
    client_address,
    network_code,
    waiting_time,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat do site"])

VISITOR_COOKIE = "visitor"
VISITOR_TTL = timedelta(days=7)
VISIBLE_MESSAGES = 100
# Depois disso, a resposta não vem mais: a página não pode mostrar "digitando" para sempre
MAX_WAIT = timedelta(minutes=2)

OFFLINE = "O chat está fora do ar. Tente em instantes."
LIMITED = {
    Scope.BURST: "Muitas mensagens em pouco tempo.",
    Scope.DAY: "Você chegou ao limite de mensagens por dia desta demonstração.",
    Scope.TOTAL: "A demonstração chegou ao limite de mensagens de hoje.",
}
# Sem JWT_SECRET, o código do IP vale até a API reiniciar
_FALLBACK_SECRET = secrets.token_bytes(32)

VisitorCookie = Annotated[str | None, Cookie(alias=VISITOR_COOKIE, max_length=100)]


def chat_id_of(visitor: str) -> str:
    """O banco guarda só o hash: quem o lesse não conseguiria entrar na conversa."""
    return hashlib.sha256(visitor.encode()).hexdigest()


@router.post("/messages", status_code=status.HTTP_202_ACCEPTED)
async def ask(
    question: ChatQuestion,
    request: Request,
    response: Response,
    queue: QueueDep,
    settings: SettingsDep,
    limiter: LimiterDep,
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
        await limiter.spend(message.key, f"web:{chat_id}", _network(request, settings))
    except RateLimitedError as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"{LIMITED[error.scope]} Tente de novo em {waiting_time(error.retry_after)}.",
            headers={"Retry-After": str(error.retry_after)},
        ) from None
    except (RedisError, OSError):
        # Sem o contador não há limite: melhor fechar do que deixar gastar a cota
        logger.exception("limite de mensagens indisponível")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, OFFLINE) from None

    try:
        await queue.enqueue(message)
    except QueueUnavailableError:
        logger.exception("fila indisponível: %s", message.key)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, OFFLINE) from None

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


@router.get("/slots")
async def read_openings(sessions: SessionsDep, settings: SettingsDep) -> list[OpenSlot]:
    """Os próximos horários com vaga. Só mostra: quem reserva é a conversa."""
    async with sessions() as session:
        tenant = await tenants.find(session, settings.tenant_slug)
        return await next_openings(session, tenant, datetime.now(UTC)) if tenant else []


@router.post("/restart", status_code=status.HTTP_204_NO_CONTENT)
async def restart(
    sessions: SessionsDep, settings: SettingsDep, visitor: VisitorCookie = None
) -> None:
    """Encerra a conversa; a próxima mensagem começa outra. O cookie fica o mesmo, para o
    limite de mensagens não zerar."""
    if visitor is None:
        return
    async with sessions.begin() as session:
        tenant = await tenants.find(session, settings.tenant_slug)
        if tenant is None:
            return
        found = await conversations.find_open(
            session, tenant.id, WebChannel.name, chat_id_of(visitor)
        )
        if found is None:
            return
        try:
            conversation = await conversations.lock_for_panel(session, tenant.id, found.id)
        except ConversationBusyError:
            raise HTTPException(status.HTTP_409_CONFLICT, "Espere a resposta chegar.") from None
        if conversation is not None:
            await handoffs.close(session, conversation)


def _network(request: Request, settings: Settings) -> str:
    # Só a quantidade, nunca os endereços: é o que ajuda a acertar TRUSTED_PROXIES no deploy
    hops = request.headers.get("x-forwarded-for", "").count(",") + 1
    logger.info("X-Forwarded-For com %d endereço(s)", hops)
    address = client_address(
        request.client.host if request.client else "desconhecido",
        request.headers.get("x-forwarded-for"),
        settings.trusted_proxies,
    )
    secret = settings.jwt_secret
    return network_code(address, secret.get_secret_value().encode() if secret else _FALLBACK_SECRET)


def _public_id(message: Message) -> uuid.UUID:
    if message.role is MessageRole.CUSTOMER and message.external_id:
        return uuid.UUID(message.external_id.rpartition(":")[2])
    return message.id
