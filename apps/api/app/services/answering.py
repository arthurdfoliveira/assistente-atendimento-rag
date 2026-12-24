"""Liga o agente ao negócio do deploy: configuração, documentos e agenda."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import Protocol, Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import UNAVAILABLE, Assistant, Reply, Turn
from app.models import Tenant
from app.rag.search import SearchHit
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


class Search(Protocol):
    async def search(self, tenant_id: uuid.UUID, question: str) -> list[SearchHit]: ...


class AgentResponder:
    def __init__(
        self,
        assistant: Assistant,
        search: Search,
        sessions: async_sessionmaker[AsyncSession],
    ) -> None:
        self._assistant = assistant
        self.search = search
        self._sessions = sessions

    def with_search(self, search: Search) -> Self:
        """O mesmo agente com outra busca. Os evals usam para simular um documento forjado."""
        return type(self)(self._assistant, search, self._sessions)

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
        search = partial(self.search.search, tenant.id)
        return await self._assistant.reply(
            inquiry.text, inquiry.history, business, search, agenda, now
        )
