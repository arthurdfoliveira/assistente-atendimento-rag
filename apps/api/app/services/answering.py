"""Liga o agente ao negócio do deploy: a configuração e os documentos dele."""

import logging
from collections.abc import Sequence
from functools import partial

from app.agent.assistant import UNAVAILABLE, Assistant, Reply, Turn
from app.models import Tenant
from app.rag.search import DocumentSearch
from app.schemas.business import BusinessConfig

logger = logging.getLogger(__name__)


class AgentResponder:
    def __init__(self, assistant: Assistant, search: DocumentSearch) -> None:
        self._assistant = assistant
        self._search = search

    async def __call__(self, tenant: Tenant, history: Sequence[Turn], question: str) -> Reply:
        if not tenant.config:
            logger.error("negócio %s sem configuração: rode make seed", tenant.slug)
            return Reply(UNAVAILABLE, "unavailable")
        business = BusinessConfig.model_validate({"name": tenant.name, **tenant.config})
        # A busca já sai presa a este negócio: o agente não tem como escolher outro
        search = partial(self._search.search, tenant.id)
        return await self._assistant.reply(question, history, business, search)
