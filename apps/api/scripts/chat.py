"""Conversa com o agente no terminal, sem Telegram nem túnel.

Usa os documentos do banco e o LLM de verdade (gasta a cota gratuita). Nada é salvo.

Uso (pela raiz do repositório):
    make conversa
"""

import asyncio

from app.agent.assistant import Turn
from app.bootstrap import build_responder
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.repositories import tenants
from app.services.messages import HISTORY_LIMIT


async def main() -> None:
    configure_logging()
    settings = Settings()
    engine = create_engine(settings.database_url)
    try:
        sessions = create_session_factory(engine)
        async with sessions.begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
        respond = await build_responder(settings, sessions)

        print(f"Conversando com {tenant.name}. Escreva 'sair' para terminar.")
        history: list[Turn] = []
        while (question := (await asyncio.to_thread(input, "\nvocê> ")).strip()) != "sair":
            if not question:
                continue
            reply = await respond(tenant, history[-HISTORY_LIMIT:], question)
            print(f"\nbot> {reply.text}\n     [{reply.kind}, {reply.model or 'mensagem fixa'}]")
            history += [Turn(True, question), Turn(False, reply.text)]
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print()
