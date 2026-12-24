"""Liga o agente ao negócio do deploy: configuração, documentos e agenda."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import UNAVAILABLE, Assistant, Reply, Turn
from app.models import Tenant
from app.rag.search import DocumentSearch
from app.repositories.agenda import CustomerKey
from app.schemas.business import BusinessConfig
from app.services.booking import CustomerAgenda

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Inquiry:
    """Uma mensagem do cliente, com tudo o que o agente precisa para responder."""

    text: str
    history: Sequence[Turn]
    channel: str
    chat_id: str
    # Identifica a mensagem: propor e confirmar precisam ser em mensagens diferentes
    message_key: str
    conversation_id: uuid.UUID | None = None


class AgentResponder:
    def __init__(
        self,
        assistant: Assistant,
        search: DocumentSearch,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self._assistant = assistant
        self._search = search
        self._sessions = sessions

    async def __call__(self, tenant: Tenant, inquiry: Inquiry) -> Reply:
        if not tenant.config:
            logger.error("negócio %s sem configuração: rode make seed", tenant.slug)
            return Reply(UNAVAILABLE, "unavailable")
        business = BusinessConfig.from_tenant(tenant.name, tenant.config)
        now = datetime.now(UTC).astimezone(business.zone)
        agenda = CustomerAgenda(
            sessions=self._sessions,
            customer=CustomerKey(tenant.id, inquiry.channel, inquiry.chat_id),
            business=business,
            now=now,
            message_key=inquiry.message_key,
            conversation_id=inquiry.conversation_id,
        )
        # A busca já sai presa a este negócio: o agente não tem como escolher outro
        search = partial(self._search.search, tenant.id)
        return await self._assistant.reply(
            inquiry.text, inquiry.history, business, search, agenda, now
        )
