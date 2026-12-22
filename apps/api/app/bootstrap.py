"""Monta as peças da aplicação a partir da configuração.

A API e o worker usam as mesmas funções, para não divergirem.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2

from app.channels.base import Channel
from app.channels.telegram import TelegramChannel
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.queue.arq import ArqQueue, create_redis
from app.queue.base import TaskQueue
from app.queue.inprocess import InProcessQueue
from app.services.messages import MessageProcessor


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


@asynccontextmanager
async def open_processor(
    settings: Settings, channels: dict[str, Channel]
) -> AsyncIterator[MessageProcessor]:
    engine = create_engine(settings.database_url)
    try:
        yield MessageProcessor(
            sessions=create_session_factory(engine),
            channels=channels,
            tenant_slug=settings.tenant_slug,
        )
    finally:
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
