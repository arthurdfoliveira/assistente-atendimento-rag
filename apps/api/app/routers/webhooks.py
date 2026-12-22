"""Webhooks dos canais.

Regra do projeto: o webhook só valida e enfileira, e responde rápido. Quem
processa é o worker.
"""

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.channels.base import Channel
from app.channels.telegram import TelegramChannel
from app.queue.base import QueueUnavailableError, TaskQueue
from app.schemas.webhooks import WebhookAck

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def get_telegram_channel(request: Request) -> Channel:
    channel: Channel | None = request.app.state.channels.get(TelegramChannel.name)
    if channel is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Canal Telegram não configurado")
    return channel


def get_queue(request: Request) -> TaskQueue:
    queue: TaskQueue = request.app.state.queue
    return queue


@router.post("/telegram", response_model=WebhookAck)
async def telegram_webhook(
    request: Request,
    channel: Annotated[Channel, Depends(get_telegram_channel)],
    queue: Annotated[TaskQueue, Depends(get_queue)],
) -> WebhookAck:
    body = await request.body()
    if not channel.verify(request.headers, body):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Origem inválida")

    # Daqui em diante a origem é confiável. Qualquer coisa que não entendemos
    # recebe 200 "ignored": com erro, o canal reenviaria o mesmo update por horas.
    try:
        payload = json.loads(body)
    except ValueError:
        logger.warning("webhook com corpo que não é JSON: %s", channel.name)
        return WebhookAck(status="ignored")

    message = channel.parse(payload) if isinstance(payload, dict) else None
    if message is None:
        return WebhookAck(status="ignored")

    try:
        await queue.enqueue(message)
    except QueueUnavailableError:
        # Aqui o erro é de propósito: o canal guarda a mensagem e reenvia depois
        logger.exception("fila indisponível: %s", message.key)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Tente de novo em instantes"
        ) from None
    return WebhookAck(status="accepted")
