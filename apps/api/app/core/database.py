"""Conexão assíncrona com o Postgres."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str) -> AsyncEngine:
    # pool_pre_ping testa a conexão antes de usar: em hospedagem gratuita o banco
    # suspende quando ocioso, e as conexões guardadas no pool morrem.
    # hide_parameters tira os valores das mensagens de erro: sem ele, uma falha ao
    # gravar poria no log o que o cliente escreveu.
    return create_async_engine(database_url, pool_pre_ping=True, hide_parameters=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: por padrão, ler um atributo depois do commit dispara
    # uma consulta escondida, e isso não funciona em código async.
    return async_sessionmaker(engine, expire_on_commit=False)


def migrate(database_url: str) -> None:
    """Aplica as migrations que faltam. Chame em outra thread: o Alembic abre o próprio laço."""
    config = Config(Path(__file__).parents[2] / "alembic.ini")
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
