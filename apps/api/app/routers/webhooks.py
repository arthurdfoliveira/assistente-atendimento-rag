"""Webhooks dos canais.

Regra do projeto: o webhook só valida e enfileira, e responde rápido. Quem
processa é o worker.
"""

import json
import logging
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.channels.base import WebhookChannel
from app.channels.telegram import TelegramChannel
from app.channels.whatsapp import (
    SANDBOX_CODE_HEADER,
    WhatsAppChannel,
    WhatsAppSandboxChannel,
)
from app.queue.base import QueueUnavailableError, TaskQueue
from app.routers.deps import QueueDep
from app.schemas.webhooks import WebhookAck

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _configured(request: Request, name: str) -> WebhookChannel:
    channel: WebhookChannel | None = request.app.state.channels.get(name)
    if channel is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Canal {name} não configurado")
    return channel


@router.post("/telegram", response_model=WebhookAck)
async def telegram_webhook(request: Request, queue: QueueDep) -> WebhookAck:
    return await _receive(request, _configured(request, TelegramChannel.name), queue)


@router.post("/whatsapp", response_model=WebhookAck)
async def whatsapp_webhook(request: Request, queue: QueueDep) -> WebhookAck:
    channel = _configured(request, WhatsAppChannel.name)
    if isinstance(channel, WhatsAppSandboxChannel):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return await _receive(request, channel, queue)


@router.post("/whatsapp/sandbox/{secret}", response_model=WebhookAck, include_in_schema=False)
async def whatsapp_sandbox_webhook(request: Request, secret: str, queue: QueueDep) -> WebhookAck:
    """O ambiente de testes não assina o que manda: o endereço leva um código secreto."""
    channel = _configured(request, WhatsAppChannel.name)
    if not isinstance(channel, WhatsAppSandboxChannel):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return await _receive(request, channel, queue, {SANDBOX_CODE_HEADER: secret})


@router.get("/whatsapp", response_class=PlainTextResponse)
async def confirm_whatsapp_webhook(
    request: Request,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge", max_length=200)] = "",
) -> str:
    """A Meta chama uma vez, ao cadastrar o endereço, e espera o desafio de volta."""
    channel = _configured(request, WhatsAppChannel.name)
    if not (isinstance(channel, WhatsAppChannel) and channel.accepts_subscription(mode, token)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Token de verificação inválido")
    return challenge


async def _receive(
    request: Request,
    channel: WebhookChannel,
    queue: TaskQueue,
    proof: Mapping[str, str] | None = None,
) -> WebhookAck:
    body = await request.body()
    if not channel.verify(proof or request.headers, body):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Origem inválida")

    # Daqui em diante a origem é confiável. Qualquer coisa que não entendemos
    # recebe 200 "ignored": com erro, o canal reenviaria o mesmo update por horas.
    try:
        payload = json.loads(body)
    except ValueError:
        logger.warning("webhook com corpo que não é JSON: %s", channel.name)
        return WebhookAck(status="ignored")

    messages = channel.parse(payload) if isinstance(payload, dict) else []
    for message in messages:
        try:
            await queue.enqueue(message)
        except QueueUnavailableError:
            # Aqui o erro é de propósito: o canal guarda tudo e reenvia depois. As que já
            # entraram na fila chegam repetidas, e o processamento descarta.
            logger.exception("fila indisponível: %s", message.key)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE, "Tente de novo em instantes"
            ) from None
    return WebhookAck(status="accepted" if messages else "ignored")
