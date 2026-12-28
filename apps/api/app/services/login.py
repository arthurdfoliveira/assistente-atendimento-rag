"""Login do painel, com limite de tentativas."""

import asyncio

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.models import User
from app.repositories import users

MAX_ATTEMPTS = 5
LOCK_SECONDS = 15 * 60


class InvalidCredentialsError(Exception):
    """E-mail ou senha errados. Não diz qual, para não revelar quem tem conta."""


class TooManyAttemptsError(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(retry_after)
        self.retry_after = retry_after


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def authenticate(session: AsyncSession, redis: Redis, email: str, password: str) -> User:
    email = normalize_email(email)
    key = f"login:{email}"
    # Conta antes de conferir a senha: se contasse depois, várias tentativas ao mesmo
    # tempo passariam todas antes de a primeira ser contada.
    attempts = await redis.incr(key)
    if attempts == 1:
        await redis.expire(key, LOCK_SECONDS)
    if attempts > MAX_ATTEMPTS:
        raise TooManyAttemptsError(max(await redis.ttl(key), 1))

    user = await users.find_by_email(session, email)
    # O argon2 ocupa a CPU por dezenas de milissegundos: em outra thread, não trava a API
    password_hash = user.password_hash if user else None
    if not await asyncio.to_thread(verify_password, password, password_hash) or user is None:
        raise InvalidCredentialsError

    await redis.delete(key)
    return user
