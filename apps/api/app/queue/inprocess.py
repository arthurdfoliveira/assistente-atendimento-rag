"""Fila dentro do processo da API, para hospedagem gratuita sem worker separado.

A troca, registrada no ADR 001: se o processo morrer, o que estava na fila se
perde. Ao parar normalmente, ela espera as mensagens em andamento.
"""

import asyncio
import logging

from app.channels.base import IncomingMessage
from app.queue.base import MAX_ATTEMPTS, MessageHandler, retry_delay

logger = logging.getLogger(__name__)


class InProcessQueue:
    def __init__(self, handler: MessageHandler, concurrency: int = 5) -> None:
        self._handler = handler
        self._slots = asyncio.Semaphore(concurrency)
        # O asyncio guarda só uma referência fraca às tarefas: sem este conjunto,
        # o coletor de lixo poderia apagar uma no meio da execução.
        self._tasks: set[asyncio.Task[None]] = set()

    async def enqueue(self, message: IncomingMessage) -> None:
        task = asyncio.create_task(self._run(message))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, message: IncomingMessage) -> None:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                async with self._slots:
                    await self._handler(message)
                return
            except Exception as error:
                if attempt == MAX_ATTEMPTS:
                    logger.exception("mensagem abandonada: %s", message.key)
                    return
                logger.warning("falha na tentativa %d (%r): %s", attempt, error, message.key)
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
