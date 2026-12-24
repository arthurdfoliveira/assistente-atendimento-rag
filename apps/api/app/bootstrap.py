"""Monta as peças da aplicação a partir da configuração.

A API e o worker usam as mesmas funções, para não divergirem.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import Assistant
from app.agent.models import build_model
from app.channels.base import Channel
from app.channels.telegram import TelegramChannel
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.queue.arq import ArqQueue, create_redis
from app.queue.base import TaskQueue
from app.queue.inprocess import InProcessQueue
from app.rag.embeddings import FastEmbedder
from app.rag.search import DocumentSearch
from app.services import slots
from app.services.answering import AgentResponder
from app.services.messages import MessageProcessor, Responder


def build_channels(settings: Settings, http: httpx2.AsyncClient) -> dict[str, Channel]:
    """Só os canais configurados. Um canal ausente aqui está desligado."""
    channels: dict[str, Channel] = {}
    if settings.telegram_bot_token and settings.telegram_webhook_secret:
        channels[TelegramChannel.name] = TelegramChannel(
            bot_token=settings.telegram_bot_token,
            webhook_secret=settings.telegram_webhook_secret,
            http=http,
        )
    return channels


async def build_responder(
    settings: Settings, sessions: async_sessionmaker[AsyncSession]
) -> Responder:
    # Carregar o modelo de embedding leva segundos: em outra thread, o processo
    # continua respondendo enquanto isso.
    embedder = await asyncio.to_thread(FastEmbedder, settings.embedding_cache_dir)
    return AgentResponder(
        Assistant(build_model(settings.llm_models)), DocumentSearch(sessions, embedder), sessions
    )


@asynccontextmanager
async def open_processor(
    settings: Settings, channels: dict[str, Channel]
) -> AsyncIterator[MessageProcessor]:
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    agenda = asyncio.create_task(slots.keep_fresh(sessions, settings.tenant_slug))
    try:
        yield MessageProcessor(
            sessions=sessions,
            channels=channels,
            tenant_slug=settings.tenant_slug,
            respond=await build_responder(settings, sessions),
        )
    finally:
        agenda.cancel()
        await asyncio.gather(agenda, return_exceptions=True)
        await engine.dispose()


@asynccontextmanager
async def open_queue(settings: Settings, channels: dict[str, Channel]) -> AsyncIterator[TaskQueue]:
    if settings.queue_backend == "arq":
        redis = create_redis(settings.redis_url)
        try:
            yield ArqQueue(redis)
        finally:
            await redis.aclose()
        return

    async with open_processor(settings, channels) as processor:
        queue = InProcessQueue(processor.process)
        try:
            yield queue
        finally:
            # Antes de fechar o banco: as mensagens em andamento ainda o usam
            await queue.drain()
