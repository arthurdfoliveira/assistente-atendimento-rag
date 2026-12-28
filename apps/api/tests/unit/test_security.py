import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.core.security import (
    SESSION_TTL,
    create_session_token,
    hash_password,
    read_session_token,
    verify_password,
)

SECRET = "segredo-de-teste-com-mais-de-32-bytes"
USER = uuid.uuid4()


def test_senha_e_guardada_so_como_hash() -> None:
    stored = hash_password("minha senha")

    assert "minha senha" not in stored
    assert stored != hash_password("minha senha")  # cada hash tem um sal diferente
    assert verify_password("minha senha", stored)
    assert not verify_password("outra", stored)


def test_usuario_inexistente_nunca_confere() -> None:
    assert not verify_password("senha que ninguém usa", None)


def test_sessao_vale_ate_vencer() -> None:
    now = datetime.now(UTC)
    old = now - SESSION_TTL - timedelta(seconds=1)

    assert read_session_token(create_session_token(USER, SECRET), SECRET) == USER
    assert read_session_token(create_session_token(USER, SECRET, old), SECRET) is None


def test_token_forjado_e_recusado() -> None:
    expires = datetime.now(UTC) + timedelta(hours=1)
    claims = {"sub": str(USER), "exp": expires}

    unsigned = jwt.encode(claims, "", algorithm="none")
    wrong_key = jwt.encode(claims, "x" * 40, algorithm="HS256")
    eternal = jwt.encode({"sub": str(USER)}, SECRET, algorithm="HS256")
    not_a_user = jwt.encode({"sub": "admin", "exp": expires}, SECRET, algorithm="HS256")

    for token in (unsigned, wrong_key, eternal, not_a_user, "lixo", ""):
        assert read_session_token(token, SECRET) is None
