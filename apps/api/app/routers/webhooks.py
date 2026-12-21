"""Webhooks dos canais.

Regra do projeto: o webhook só valida e despacha, e responde rápido. Se demorar
ou der erro, o canal reenvia a mesma mensagem.

Provisório: o despacho usa BackgroundTasks do FastAPI. Na sessão 3, a fila
(TaskQueue) entra no lugar dele, sem mudar o formato da rota.
"""

import json
import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from app.channels.base import Channel
from app.channels.telegram import TelegramChannel
from app.core.config import Settings
from app.schemas.webhooks import WebhookAck
from app.services.echo import reply_with_echo

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def get_telegram_channel(request: Request) -> Channel:
    settings: Settings = request.app.state.settings
    if settings.telegram_bot_token is None or settings.telegram_webhook_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Canal Telegram não configurado")
    return TelegramChannel(
        bot_token=settings.telegram_bot_token,
        webhook_secret=settings.telegram_webhook_secret,
        http=request.app.state.http,
    )


@router.post("/telegram", response_model=WebhookAck)
async def telegram_webhook(
    request: Request,
    background: BackgroundTasks,
    channel: Annotated[Channel, Depends(get_telegram_channel)],
) -> WebhookAck:
    body = await request.body()
    if not channel.verify(request.headers, body):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Origem inválida")

    # Daqui em diante a origem é confiável. Qualquer coisa que não entendemos
    # recebe 200 "ignored": com erro, o canal reenviaria o mesmo update por horas.
    try:
        payload = json.loads(body)
    except ValueError:
        logger.warning("webhook com corpo que não é JSON", extra={"channel": channel.name})
        return WebhookAck(status="ignored")

    message = channel.parse(payload) if isinstance(payload, dict) else None
    if message is None:
        return WebhookAck(status="ignored")

    background.add_task(reply_with_echo, channel, message)
    return WebhookAck(status="accepted")
