"""Processamento de uma mensagem recebida: guardar, responder, marcar."""

import logging
from collections.abc import Awaitable, Callable, Mapping

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.channels.base import Channel, IncomingMessage
from app.models import ConversationStatus
from app.repositories import conversations, tenants

logger = logging.getLogger(__name__)

# Recebe a mensagem e devolve o texto da resposta
Responder = Callable[[IncomingMessage], Awaitable[str]]


async def echo(message: IncomingMessage) -> str:
    """Resposta provisória, até o agente existir (sessão 6)."""
    return message.text


class MessageProcessor:
    """Pode receber a mesma mensagem várias vezes e responde uma só.

    São duas transações. A primeira só guarda a mensagem, para ela não se perder
    se a resposta falhar. A segunda trava a conversa, confere se já respondemos,
    responde e marca como processada.

    Sobra um caso: se o processo cair entre o envio e o commit, a nova tentativa
    responde de novo. O canal e o banco não dividem uma transação, então é
    preciso escolher entre repetir e deixar sem resposta. Escolhemos repetir.
    """

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        channels: Mapping[str, Channel],
        tenant_slug: str,
        respond: Responder = echo,
    ) -> None:
        self._sessions = sessions
        self._channels = channels
        self._tenant_slug = tenant_slug
        self._respond = respond

    async def process(self, incoming: IncomingMessage) -> None:
        await self._save(incoming)
        await self._reply_once(incoming)

    async def _save(self, incoming: IncomingMessage) -> None:
        async with self._sessions.begin() as session:
            tenant = await tenants.get_or_create(session, self._tenant_slug)
            # Já gravada antes: não abre conversa nova, mesmo que a dela tenha
            # sido encerrada nesse meio-tempo.
            if await conversations.find_incoming(session, tenant.id, incoming):
                return
            conversation = await conversations.get_or_create_open(session, tenant.id, incoming)
            await conversations.add_incoming(session, conversation, incoming)

    async def _reply_once(self, incoming: IncomingMessage) -> None:
        async with self._sessions.begin() as session:
            tenant = await tenants.get_or_create(session, self._tenant_slug)
            message = await conversations.find_incoming(session, tenant.id, incoming)
            if message is None:
                raise RuntimeError("mensagem não encontrada depois de gravada")

            conversation = await conversations.lock(session, message.conversation_id)
            # Relê depois da trava: enquanto esperávamos, outro worker pode ter
            # respondido esta mesma mensagem.
            await session.refresh(message)
            if message.processed_at is not None:
                return

            if tenant.bot_enabled and conversation.status is ConversationStatus.BOT:
                reply = await self._respond(incoming)
                await self._channels[incoming.channel].send_text(incoming.chat_id, reply)
                conversations.add_reply(session, conversation, reply)

            await conversations.mark_processed(session, message)

        logger.info("mensagem processada: %s", incoming.key)
