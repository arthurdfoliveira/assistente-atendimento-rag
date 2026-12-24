"""Processamento de uma mensagem recebida: guardar, responder, marcar."""

import logging
from collections.abc import Awaitable, Callable, Mapping

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import Reply, Turn
from app.channels.base import Channel, IncomingMessage
from app.models import ConversationStatus, MessageRole, Tenant
from app.repositories import conversations, tenants
from app.services.answering import Inquiry

logger = logging.getLogger(__name__)

# Quantas mensagens anteriores o agente recebe. O bastante para entender "e o outro?"
# sem gastar a cota com a conversa inteira.
HISTORY_LIMIT = 10

Responder = Callable[[Tenant, Inquiry], Awaitable[Reply]]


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
        respond: Responder,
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
                previous = await conversations.recent(session, conversation.id, HISTORY_LIMIT)
                history = [
                    Turn(from_customer=item.role is MessageRole.CUSTOMER, text=item.content)
                    for item in previous
                ]
                inquiry = Inquiry(
                    text=incoming.text,
                    history=history,
                    channel=incoming.channel,
                    chat_id=incoming.chat_id,
                    message_key=incoming.key,
                    conversation_id=conversation.id,
                )
                reply = await self._respond(tenant, inquiry)
                await self._channels[incoming.channel].send_text(incoming.chat_id, reply.text)
                conversations.add_reply(session, conversation, reply.text, reply.model)

            await conversations.mark_processed(session, message)

        logger.info("mensagem processada: %s", incoming.key)
