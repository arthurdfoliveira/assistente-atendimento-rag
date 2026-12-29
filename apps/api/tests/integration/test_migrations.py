import asyncio

from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.main import create_app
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


def test_api_atualiza_o_banco_ao_iniciar(postgres_url: str) -> None:
    url = asyncio.run(create_database(postgres_url, "ao_iniciar"))
    settings = Settings(app_env="test", database_url=url, migrate_on_start=True)

    # Duas vezes: na segunda partida não há nada a fazer
    for _ in range(2):
        with TestClient(create_app(settings)) as client:
            assert client.get("/health").status_code == 200

    assert set(Base.metadata.tables) <= asyncio.run(table_names(url))
