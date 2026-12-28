"""O que o atendente faz pelo painel: responder a um cliente e encerrar o atendimento."""

import logging
import uuid
from collections.abc import Mapping
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.channels.base import Channel, ChannelError
from app.models import Conversation, ConversationStatus, Message, Tenant
from app.repositories import conversations, handoffs

logger = logging.getLogger(__name__)

FINISHED = "O atendimento com a nossa equipe foi encerrado."
BOT_IS_BACK = 'Voltei a responder por aqui. Se precisar de uma pessoa, escreva "atendente".'


class AttendanceError(Exception):
    """A ação não foi feita. A mensagem pode ser mostrada para o atendente."""

    def __init__(self, kind: Literal["not_found", "conflict", "undelivered"], message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


class Attendance:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], channels: Mapping[str, Channel]
    ) -> None:
        self._sessions = sessions
        self._channels = channels

    async def reply(
        self, tenant_id: uuid.UUID, conversation_id: uuid.UUID, key: uuid.UUID, text: str
    ) -> Message:
        """Envia a resposta ao cliente e assume a conversa: o bot se cala nela.

        `key` identifica o envio. Repetir a mesma, por clique duplo ou queda de rede,
        devolve a mensagem que já foi, sem mandar outra.
        """
        external_id = f"panel:{key}"
        async with self._sessions.begin() as session:
            # A trava é a mesma do bot: ou ele termina de responder antes, ou nem começa
            conversation = await self._lock(session, tenant_id, conversation_id)
            if sent := await conversations.find_by_external_id(session, conversation, external_id):
                return sent
            if conversation.status is ConversationStatus.CLOSED:
                raise AttendanceError("conflict", "Esta conversa já foi encerrada.")
            channel = self._channels.get(conversation.channel)
            if channel is None:
                raise AttendanceError("conflict", "O canal desta conversa está desligado.")

            conversation.status = ConversationStatus.HUMAN
            message = await conversations.add_human_reply(session, conversation, text, external_id)
            try:
                # Por último: se o canal recusar, nada do que veio antes é gravado
                await channel.send_text(conversation.external_chat_id, text)
            except ChannelError as error:
                logger.warning("resposta do atendente não entregue: %s", error)
                raise AttendanceError(
                    "undelivered", "A mensagem não foi entregue ao cliente. Tente de novo."
                ) from None
            return message

    async def finish(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        """Devolve a conversa ao bot e avisa o cliente. Repetir não avisa de novo."""
        async with self._sessions.begin() as session:
            conversation = await self._lock(session, tenant_id, conversation_id)
            if conversation.status is not ConversationStatus.HUMAN:
                return
            await handoffs.finish(session, conversation)

            tenant = await session.get_one(Tenant, tenant_id)
            text = f"{FINISHED} {BOT_IS_BACK}" if tenant.bot_enabled else FINISHED
            channel = self._channels.get(conversation.channel)
            if channel is None:
                return
            try:
                await channel.send_text(conversation.external_chat_id, text)
            except ChannelError as error:
                # Quem bloqueou o bot não recebe o aviso, mas precisa poder sair da fila
                logger.warning("aviso de encerramento não entregue: %s", error)
                return
            conversations.add_reply(session, conversation, text, model=None)

    async def _lock(
        self, session: AsyncSession, tenant_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> Conversation:
        try:
            conversation = await conversations.lock_for_panel(session, tenant_id, conversation_id)
        except conversations.ConversationBusyError:
            raise AttendanceError(
                "conflict", "O bot está respondendo neste momento. Tente de novo em instantes."
            ) from None
        if conversation is None:
            raise AttendanceError("not_found", "Conversa não encontrada")
        return conversation
