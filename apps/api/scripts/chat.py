"""Conversa com o agente no terminal, sem Telegram nem túnel.

Usa os documentos do banco e o LLM de verdade (gasta a cota gratuita). A conversa não é
salva, mas os agendamentos são de verdade.

Uso (pela raiz do repositório):
    make conversa
"""

import asyncio
import uuid

from app.agent.assistant import Turn
from app.bootstrap import build_embedder, build_responder
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.repositories import tenants
from app.services import slots
from app.services.answering import Inquiry
from app.services.messages import HISTORY_LIMIT


async def main() -> None:
    configure_logging()
    settings = Settings()
    engine = create_engine(settings.database_url)
    try:
        sessions = create_session_factory(engine)
        async with sessions.begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
            await slots.refresh(session, tenant)
        respond = build_responder(settings, sessions, await build_embedder(settings))

        print(f"Conversando com {tenant.name}. Escreva 'sair' para terminar.")
        history: list[Turn] = []
        while (question := (await asyncio.to_thread(input, "\nvocê> ")).strip()) != "sair":
            if not question:
                continue
            reply = await respond(
                tenant,
                Inquiry(
                    text=question,
                    history=history[-HISTORY_LIMIT:],
                    channel="terminal",
                    chat_id="local",
                    message_key=str(uuid.uuid4()),
                ),
            )
            print(f"\nbot> {reply.text}\n     [{reply.kind}, {reply.model or 'mensagem fixa'}]")
            for source in reply.sources:
                print(f"     fonte: {source.title}")
            if reply.handoff:
                print("     No Telegram, o bot ficaria calado agora. Aqui a conversa continua.")
            history += [Turn(True, question), Turn(False, reply.text)]
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print()
