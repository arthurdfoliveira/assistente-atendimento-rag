"""Ambiente do Alembic: diz a ele onde está o banco e quais são os modelos."""

import asyncio
import logging

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.models import Base


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    # Os testes passam a URL do banco descartável; no uso normal vem do ambiente
    url = context.config.attributes.get("database_url") or get_settings().database_url
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run_migrations)
    await engine.dispose()


# Pela linha de comando, mostra qual migration está rodando. Os testes cuidam do
# próprio log.
if "database_url" not in context.config.attributes:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

asyncio.run(main())
