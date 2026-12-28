"""Fila dentro do processo da API, para hospedagem gratuita sem worker separado.

A troca, registrada no ADR 001: se o processo morrer, o que estava na fila se
perde. Ao parar normalmente, ela espera as mensagens em andamento.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from functools import partial

from app.channels.base import IncomingMessage
from app.queue.base import (
    MAX_ATTEMPTS,
    DocumentHandler,
    MessageHandler,
    QueueUnavailableError,
    retry_delay,
)

logger = logging.getLogger(__name__)


class InProcessQueue:
    def __init__(
        self,
        handler: MessageHandler,
        document_handler: DocumentHandler | None = None,
        concurrency: int = 5,
    ) -> None:
        self._handler = handler
        self._document_handler = document_handler
        self._slots = asyncio.Semaphore(concurrency)
        # O asyncio guarda só uma referência fraca às tarefas: sem este conjunto,
        # o coletor de lixo poderia apagar uma no meio da execução.
        self._tasks: set[asyncio.Task[None]] = set()

    async def enqueue(self, message: IncomingMessage) -> None:
        self._start(partial(self._handler, message), message.key)

    async def enqueue_document(self, document_id: uuid.UUID) -> None:
        if self._document_handler is None:
            raise QueueUnavailableError("sem processador de documentos")
        self._start(partial(self._document_handler, document_id), f"documento:{document_id}")

    def _start(self, work: Callable[[], Awaitable[None]], key: str) -> None:
        task = asyncio.create_task(self._run(work, key))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, work: Callable[[], Awaitable[None]], key: str) -> None:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                async with self._slots:
                    await work()
                return
            except Exception as error:
                if attempt == MAX_ATTEMPTS:
                    logger.exception("mensagem abandonada: %s", key)
                    return
                logger.warning("falha na tentativa %d (%r): %s", attempt, error, key)
            # Fora do semáforo: quem espera não ocupa a vaga de quem pode trabalhar
            await asyncio.sleep(retry_delay(attempt))

    async def drain(self, max_wait: float = 10) -> None:
        """Espera as mensagens em andamento e cancela o que passar do prazo."""
        if not self._tasks:
            return
        _, pending = await asyncio.wait(self._tasks, timeout=max_wait)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
