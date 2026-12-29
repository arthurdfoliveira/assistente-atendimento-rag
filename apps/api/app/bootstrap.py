"""Monta as peças da aplicação a partir da configuração.

A API e o worker usam as mesmas funções, para não divergirem.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx2
from arq import ArqRedis
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import Assistant
from app.agent.models import build_model
from app.channels.base import Channel
from app.channels.telegram import TelegramChannel
from app.channels.web import WebChannel
from app.channels.whatsapp import WhatsAppChannel, WhatsAppSandboxChannel
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.queue.arq import ArqQueue
from app.queue.base import TaskQueue
from app.queue.inprocess import InProcessQueue
from app.rag.embeddings import Embedder, LocalEmbedder
from app.rag.ingestion import DocumentIngestor
from app.rag.search import DocumentSearch
from app.services import retention, slots
from app.services.answering import AgentResponder
from app.services.documents import DocumentProcessor
from app.services.messages import MessageProcessor
from app.services.rate_limit import RateLimiter


def build_channels(settings: Settings, http: httpx2.AsyncClient) -> dict[str, Channel]:
    """Só os canais configurados. Um canal ausente aqui está desligado."""
    channels: dict[str, Channel] = {WebChannel.name: WebChannel()}
    if settings.telegram_bot_token and settings.telegram_webhook_secret:
        channels[TelegramChannel.name] = TelegramChannel(
            bot_token=settings.telegram_bot_token,
            webhook_secret=settings.telegram_webhook_secret,
            http=http,
        )
    if settings.whatsapp_sandbox_key:
        channels[WhatsAppSandboxChannel.name] = WhatsAppSandboxChannel(
            settings.whatsapp_sandbox_key, http
        )
    elif (
        settings.whatsapp_access_token
        and settings.whatsapp_phone_number_id
        and settings.whatsapp_app_secret
        and settings.whatsapp_verify_token
    ):
        channels[WhatsAppChannel.name] = WhatsAppChannel(
            access_token=settings.whatsapp_access_token,
            phone_number_id=settings.whatsapp_phone_number_id,
            app_secret=settings.whatsapp_app_secret,
            verify_token=settings.whatsapp_verify_token,
            http=http,
        )
    return channels


async def build_embedder(settings: Settings) -> Embedder:
    # Carregar o modelo leva segundos: em outra thread, o processo continua respondendo
    return await asyncio.to_thread(LocalEmbedder, settings.embedding_cache_dir)


def build_responder(
    settings: Settings, sessions: async_sessionmaker[AsyncSession], embedder: Embedder
) -> AgentResponder:
    return AgentResponder(
        Assistant(build_model(settings.llm_models)), DocumentSearch(sessions, embedder), sessions
    )


@dataclass(frozen=True)
class Processors:
    messages: MessageProcessor
    documents: DocumentProcessor


@asynccontextmanager
async def open_processors(
    settings: Settings, channels: dict[str, Channel], redis: Redis
) -> AsyncIterator[Processors]:
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    chores = [asyncio.create_task(slots.keep_fresh(sessions, settings.tenant_slug))]
    if settings.retention_days:
        chores.append(asyncio.create_task(retention.keep_clean(sessions, settings.retention_days)))
    try:
        # Um modelo de embedding só, usado pela busca e pelos documentos
        embedder = await build_embedder(settings)
        yield Processors(
            messages=MessageProcessor(
                sessions=sessions,
                channels=channels,
                tenant_slug=settings.tenant_slug,
                respond=build_responder(settings, sessions, embedder),
                limiter=RateLimiter(redis, settings),
            ),
            documents=DocumentProcessor(sessions, DocumentIngestor(sessions, embedder)),
        )
    finally:
        for chore in chores:
            chore.cancel()
        await asyncio.gather(*chores, return_exceptions=True)
        await engine.dispose()


@asynccontextmanager
async def open_queue(
    settings: Settings, channels: dict[str, Channel], redis: ArqRedis
) -> AsyncIterator[TaskQueue]:
    if settings.queue_backend == "arq":
        yield ArqQueue(redis)
        return

    async with open_processors(settings, channels, redis) as processors:
        queue = InProcessQueue(processors.messages.process, processors.documents.process)
        try:
            yield queue
        finally:
            # Antes de fechar o banco: as tarefas em andamento ainda o usam
            await queue.drain()
