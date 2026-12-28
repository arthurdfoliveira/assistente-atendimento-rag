"""Postgres descartável para os testes de integração.

O testcontainers sobe um container com a mesma imagem do Compose, em uma porta
livre, e o remove no fim. O banco de desenvolvimento nunca é tocado.
"""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core.database import create_engine, create_session_factory
from app.models import Tenant

API_DIR = Path(__file__).parents[2]


def alembic_config(database_url: str) -> Config:
    config = Config(API_DIR / "alembic.ini")
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    # Um container para a suíte inteira: subir um por teste levaria minutos
    with PostgresContainer("pgvector/pgvector:pg17", driver="asyncpg") as container:
        yield container.get_connection_url()


@pytest.fixture(scope="session")
def migrated_url(postgres_url: str) -> str:
    # O schema vem das migrations, não de create_all: é o que roda em produção
    command.upgrade(alembic_config(postgres_url), "head")
    return postgres_url


@pytest.fixture
async def session(migrated_url: str) -> AsyncIterator[AsyncSession]:
    """Sessão dentro de uma transação que é desfeita no fim de cada teste."""
    engine = create_async_engine(migrated_url, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        async with AsyncSession(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as db:
            yield db
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def tenant(session: AsyncSession) -> Tenant:
    tenant = Tenant(slug="negocio-teste", name="Negócio Teste")
    session.add(tenant)
    await session.flush()
    return tenant


@pytest.fixture
async def sessions(migrated_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Para código que abre as próprias transações: grava de verdade e apaga no fim."""
    engine = create_engine(migrated_url)
    yield create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE tenants CASCADE"))
    await engine.dispose()


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    with RedisContainer("redis:7-alpine") as container:
        yield f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0"
