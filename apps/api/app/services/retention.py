"""Apaga o que os visitantes da demonstração deixaram para trás.

A página pede para ninguém escrever dados pessoais, mas alguém vai escrever.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import retention

logger = logging.getLogger(__name__)

CLEAN_SECONDS = 6 * 60 * 60


async def keep_clean(sessions: async_sessionmaker[AsyncSession], days: int) -> None:
    """Roda para sempre, algumas vezes por dia."""
    while True:
        try:
            async with sessions.begin() as session:
                limit = datetime.now(UTC) - timedelta(days=days)
                if count := await retention.delete_older_than(session, limit):
                    logger.info("%d conversas antigas apagadas", count)
        except Exception:
            logger.exception("falha ao apagar conversas antigas")
        await asyncio.sleep(CLEAN_SECONDS)
