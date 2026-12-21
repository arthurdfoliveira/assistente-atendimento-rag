"""Resposta em eco: provisória, até o agente existir (sessão 6)."""

import logging

from app.channels.base import Channel, IncomingMessage

logger = logging.getLogger(__name__)


async def reply_with_echo(channel: Channel, message: IncomingMessage) -> None:
    try:
        await channel.send_text(message.chat_id, message.text)
    except Exception:
        # Roda em segundo plano, depois da resposta ao canal: não há quem
        # receba o erro, então ele vai para o log (sem dados sensíveis).
        logger.exception(
            "falha ao enviar eco",
            extra={"channel": channel.name, "external_id": message.external_id},
        )
