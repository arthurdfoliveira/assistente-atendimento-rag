"""Worker do arq: tira mensagens da fila do Redis e as processa.

Roda com `arq app.worker.WorkerSettings`. Com QUEUE_BACKEND=inprocess ele não é
usado: a própria API processa.
"""

import logging
import uuid
from contextlib import AsyncExitStack
from dataclasses import replace
from typing import Any, ClassVar

import httpx2
from arq import Retry, func
from arq.connections import RedisSettings

from app.bootstrap import build_channels, open_processors
from app.channels.base import IncomingMessage
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.telemetry import configure_telemetry
from app.queue.arq import DOCUMENT_JOB_NAME, JOB_NAME, deserialize, serialize
from app.queue.base import MAX_ATTEMPTS, DocumentHandler, MessageHandler, retry_delay

logger = logging.getLogger(__name__)


async def process_message(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    message = IncomingMessage.model_validate(payload)
    handler: MessageHandler = ctx["handler"]
    attempt: int = ctx["job_try"]
    try:
        await handler(message)
    except Exception as error:
        if attempt >= MAX_ATTEMPTS:
            # Sem `raise`: o arq registraria o mesmo erro de novo
            logger.exception("mensagem abandonada: %s", message.key)
            return
        logger.warning("falha na tentativa %d (%r): %s", attempt, error, message.key)
        # O arq só tenta de novo quando recebe Retry; outra exceção encerra o job
        raise Retry(defer=retry_delay(attempt)) from error


async def process_document(ctx: dict[str, Any], document_id: str) -> None:
    # O processador guarda o erro no próprio documento, então não há o que repetir aqui
    handler: DocumentHandler = ctx["document_handler"]
    await handler(uuid.UUID(document_id))


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    settings = get_settings()
    configure_telemetry(settings, "worker")
    resources = AsyncExitStack[bool | None]()
    http = await resources.enter_async_context(httpx2.AsyncClient(timeout=10))
    processors = await resources.enter_async_context(
        open_processors(settings, build_channels(settings, http), ctx["redis"])
    )
    ctx["handler"] = processors.messages.process
    ctx["document_handler"] = processors.documents.process
    ctx["resources"] = resources


async def shutdown(ctx: dict[str, Any]) -> None:
    # Interrompido antes de terminar de iniciar, ainda não há o que fechar
    if resources := ctx.get("resources"):
        await resources.aclose()


class WorkerSettings:
    functions: ClassVar = [
        func(process_message, name=JOB_NAME, max_tries=MAX_ATTEMPTS),
        func(process_document, name=DOCUMENT_JOB_NAME, max_tries=MAX_ATTEMPTS),
    ]
    on_startup = startup
    on_shutdown = shutdown
    # O padrão do arq é desistir em 1 s, e aí o worker morre. Um pico de uso da máquina, como
    # carregar o modelo de embedding, já passa disso.
    redis_settings = replace(RedisSettings.from_dsn(get_settings().redis_url), conn_timeout=15)
    job_serializer = serialize
    job_deserializer = deserialize
    # Cabe o pior caso do agente: duas tentativas de 40 s e a pausa entre elas
    job_timeout = 120
    # Cada mensagem usa até 2 conexões com o banco ao mesmo tempo, e o pool tem 15
    max_jobs = 5
    # Ao receber o sinal de parada, termina o que está fazendo antes de sair
    job_completion_wait = 8
    # Com que frequência grava o sinal de vida lido por `arq --check`
    health_check_interval = 10
