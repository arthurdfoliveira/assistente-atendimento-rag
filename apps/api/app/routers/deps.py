"""Dependências comuns às rotas do painel."""

from collections.abc import Mapping
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.channels.base import Channel
from app.core.config import Settings
from app.core.security import SESSION_COOKIE, read_session_token
from app.models import User
from app.queue.base import TaskQueue
from app.repositories import users
from app.services.rate_limit import RateLimiter


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    """A fábrica, e não uma sessão pronta: a rota escolhe quando confirmar a transação.

    Uma dependência com `yield` só confirmaria depois de a resposta sair, e o worker
    poderia procurar um documento que ainda não foi gravado.
    """
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    return sessions


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis
    return redis


def get_queue(request: Request) -> TaskQueue:
    queue: TaskQueue = request.app.state.queue
    return queue


def get_channels(request: Request) -> Mapping[str, Channel]:
    channels: Mapping[str, Channel] = request.app.state.channels
    return channels


def get_limiter(request: Request) -> RateLimiter:
    return RateLimiter(get_redis(request), get_settings(request))


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionsDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]
RedisDep = Annotated[Redis, Depends(get_redis)]
QueueDep = Annotated[TaskQueue, Depends(get_queue)]
ChannelsDep = Annotated[Mapping[str, Channel], Depends(get_channels)]
LimiterDep = Annotated[RateLimiter, Depends(get_limiter)]


def get_jwt_secret(settings: SettingsDep) -> str:
    if settings.jwt_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Painel não configurado")
    return settings.jwt_secret.get_secret_value()


SecretDep = Annotated[str, Depends(get_jwt_secret)]


async def get_current_user(request: Request, sessions: SessionsDep, secret: SecretDep) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    user_id = read_session_token(token, secret) if token else None
    if user_id is not None:
        async with sessions() as session:
            # Consulta a cada chamada: apagar o usuário derruba a sessão na hora
            if user := await users.get(session, user_id):
                return user
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Faça login")


UserDep = Annotated[User, Depends(get_current_user)]
