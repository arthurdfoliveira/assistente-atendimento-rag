"""Processamento de uma mensagem recebida: guardar, responder, marcar."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime

from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import UNAVAILABLE, Reply, Turn
from app.channels.base import Channel, IncomingMessage
from app.channels.web import WebChannel
from app.core.telemetry import describe, step
from app.models import Conversation, ConversationStatus, HandoffReason, MessageRole, Tenant
from app.repositories import conversations, handoffs, tenants
from app.schemas.business import BusinessConfig
from app.services import handoff
from app.services.answering import Inquiry
from app.services.rate_limit import RateLimitedError, RateLimiter, Scope

logger = logging.getLogger(__name__)

# Quantas mensagens anteriores o agente recebe. O bastante para entender "e o outro?"
# sem gastar a cota com a conversa inteira.
HISTORY_LIMIT = 10

# Acima disso, o cliente recebe um pedido para resumir. Textos enormes gastam a cota e são
# um jeito comum de tentar confundir o modelo.
MAX_QUESTION_CHARS = 1000
TOO_LONG = "Sua mensagem ficou muito longa para mim. Pode resumir em poucas frases?"

LIMITED = {
    Scope.BURST: "Você mandou muitas mensagens em pouco tempo. Espere um minuto e escreva de novo.",
    Scope.DAY: "Você chegou ao limite de mensagens por dia desta demonstração. Volte amanhã ou"
    ' escreva "atendente" para falar com uma pessoa.',
    Scope.TOTAL: "A demonstração chegou ao limite de mensagens de hoje. Volte amanhã ou escreva"
    ' "atendente" para falar com uma pessoa.',
}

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
        limiter: RateLimiter | None = None,
    ) -> None:
        self._sessions = sessions
        self._channels = channels
        self._tenant_slug = tenant_slug
        self._respond = respond
        self._limiter = limiter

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

            with step("mensagem", canal=incoming.channel, conversa=str(conversation.id)):
                reply = await self._answer(session, tenant, conversation, incoming)
                if reply is not None:
                    with step("enviar"):
                        channel = self._channels[incoming.channel]
                        await channel.send_text(incoming.chat_id, reply.text)
                # Do ponto de vista do cliente: inclui a espera na fila
                waited = datetime.now(UTC) - message.created_at
                describe(
                    resposta=reply.kind if reply else "calado",
                    modelo=reply.model if reply else None,
                    agenda=reply.outcome if reply else None,
                    atendente=reply.handoff if reply else None,
                    segundos=round(waited.total_seconds(), 2),
                )
            if reply is not None:
                sources = [{"title": hit.title, "content": hit.content} for hit in reply.sources]
                conversations.add_reply(
                    session, conversation, reply.text, reply.model, sources or None
                )

            await conversations.mark_processed(session, message)

        logger.info("mensagem processada: %s", incoming.key)

    async def _answer(
        self,
        session: AsyncSession,
        tenant: Tenant,
        conversation: Conversation,
        incoming: IncomingMessage,
    ) -> Reply | None:
        """A resposta para esta mensagem, ou None para ficar calado."""
        if conversation.status is ConversationStatus.HUMAN:
            if not (tenant.bot_enabled and handoff.is_return_command(incoming.text)):
                return None  # quem responde agora é o atendente
            await handoffs.finish(session, conversation)
            return Reply(handoff.WELCOME_BACK, "chat")

        calls_human = handoff.is_call_command(incoming.text) and bool(tenant.config)
        if not tenant.bot_enabled and not calls_human:
            # Avisa uma vez só: repetir a cada mensagem seria pior do que o silêncio
            told = await conversations.last_reply(session, conversation.id) == handoff.BOT_OFF
            return None if told else Reply(handoff.BOT_OFF, "unavailable")

        if len(incoming.text) > MAX_QUESTION_CHARS:
            return Reply(TOO_LONG, "chat")

        if calls_human:
            # Sem passar pelo LLM: funciona mesmo com todos os modelos fora do ar
            business = BusinessConfig.from_tenant(tenant.name, tenant.config)
            reason = HandoffReason.REQUESTED
            text = handoff.handoff_message(
                business, datetime.now(UTC), reason, bot_enabled=tenant.bot_enabled
            )
            reply = Reply(text, "action", handoff=reason)
        elif refusal := await self._over_limit(incoming):
            told = await conversations.last_reply(session, conversation.id) == refusal.text
            return None if told else refusal
        else:
            previous = await conversations.recent(session, conversation.id, HISTORY_LIMIT)
            reply = await self._respond(
                tenant,
                Inquiry(
                    text=incoming.text,
                    history=[
                        Turn(
                            from_customer=item.role is MessageRole.CUSTOMER,
                            text=item.content[:MAX_QUESTION_CHARS],
                        )
                        for item in previous
                    ],
                    channel=incoming.channel,
                    chat_id=incoming.chat_id,
                    message_key=incoming.key,
                    conversation_id=conversation.id,
                ),
            )
        if reply.handoff is not None:
            await handoffs.start(session, conversation, reply.handoff)
        return reply

    async def _over_limit(self, incoming: IncomingMessage) -> Reply | None:
        """O aviso de limite, ou None se a mensagem pode ir para a IA."""
        # O chat do site já contou na entrada, onde se conhece o IP
        if self._limiter is None or incoming.channel == WebChannel.name:
            return None
        try:
            await self._limiter.spend(incoming.key, f"{incoming.channel}:{incoming.chat_id}")
        except RateLimitedError as error:
            logger.info("limite de mensagens: %s", error.scope)
            describe(limite=error.scope)
            return Reply(LIMITED[error.scope], "unavailable")
        except (RedisError, OSError):
            logger.exception("limite de mensagens indisponível")
            return Reply(UNAVAILABLE, "unavailable")
        return None
