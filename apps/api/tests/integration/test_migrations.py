import asyncio

from alembic import command
from sqlalchemy import inspect, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.models import Base
from tests.integration.conftest import alembic_config


async def create_database(url: str, name: str) -> str:
    """Cria um banco vazio no mesmo container, para não mexer no dos outros testes."""
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.execute(text(f"CREATE DATABASE {name}"))
    await engine.dispose()
    return make_url(url).set(database=name).render_as_string(hide_password=False)


async def table_names(url: str) -> set[str]:
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.connect() as connection:
        names = await connection.run_sync(lambda sync: inspect(sync).get_table_names())
    await engine.dispose()
    return set(names)


def test_migrations_sobem_descem_e_sobem_de_novo(postgres_url: str) -> None:
    url = asyncio.run(create_database(postgres_url, "ida_e_volta"))
    config = alembic_config(url)
    expected = set(Base.metadata.tables) | {"alembic_version"}

    command.upgrade(config, "head")
    assert asyncio.run(table_names(url)) == expected

    command.downgrade(config, "base")
    assert asyncio.run(table_names(url)) == {"alembic_version"}

    command.upgrade(config, "head")
    assert asyncio.run(table_names(url)) == expected


def test_modelos_e_migrations_nao_divergem(migrated_url: str) -> None:
    # Falha se alguém mudar um modelo e esquecer de criar a migration
    command.check(alembic_config(migrated_url))
