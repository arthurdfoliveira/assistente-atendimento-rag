"""Senhas e sessão do painel."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

SESSION_COOKIE = "session"
SESSION_TTL = timedelta(hours=8)
ALGORITHM = "HS256"

# argon2 com os parâmetros recomendados: lento de propósito, para encarecer quem tenta
# adivinhar senhas a partir de um banco vazado
_hasher = PasswordHash.recommended()
# Conferido quando o e-mail não existe, para a resposta levar o mesmo tempo. Sem isso,
# medir a demora revelaria quais e-mails têm conta.
_DUMMY_HASH = _hasher.hash("senha que ninguém usa")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    matches = _hasher.verify(password, password_hash or _DUMMY_HASH)
    return matches and password_hash is not None


def create_session_token(user_id: uuid.UUID, secret: str, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    claims = {"sub": str(user_id), "iat": now, "exp": now + SESSION_TTL}
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read_session_token(token: str, secret: str) -> uuid.UUID | None:
    """De quem é a sessão, ou None se o token for inválido ou tiver vencido."""
    try:
        # A lista fixa de algoritmos impede o truque de mandar um token "sem assinatura"
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]}
        )
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
