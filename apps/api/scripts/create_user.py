"""Cria um usuário do painel ou troca a senha de um que já existe.

Uso (pela raiz do repositório):
    make usuario EMAIL=voce@exemplo.com
"""

import argparse
import asyncio
import getpass
import sys

from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.core.security import hash_password
from app.repositories import tenants, users
from app.services.login import normalize_email

MIN_PASSWORD = 10


async def save(email: str, name: str, password: str) -> None:
    settings = Settings()
    engine = create_engine(settings.database_url)
    try:
        async with create_session_factory(engine).begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
            await users.save(session, tenant.id, email, name, hash_password(password))
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    email = normalize_email(parser.parse_args().email)
    if "@" not in email:
        print("Erro: e-mail inválido.", file=sys.stderr)
        return 1

    name = input("Nome: ").strip() or email.split("@")[0]
    # getpass não mostra a senha nem a deixa no histórico do terminal
    password = getpass.getpass(f"Senha (mínimo de {MIN_PASSWORD} caracteres): ")
    if len(password) < MIN_PASSWORD:
        print(f"Erro: a senha precisa de pelo menos {MIN_PASSWORD} caracteres.", file=sys.stderr)
        return 1
    if getpass.getpass("Repita a senha: ") != password:
        print("Erro: as senhas não são iguais.", file=sys.stderr)
        return 1

    asyncio.run(save(email, name, password))
    print(f"Pronto: {email} pode entrar no painel.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
