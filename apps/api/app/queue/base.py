"""Contrato da fila de tarefas.

O resto da API só conhece `TaskQueue`. Qual implementação roda por trás (arq na
máquina local, tarefas dentro da API em produção) é configuração: ver ADR 001,
decisão 2.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Protocol

from app.channels.base import IncomingMessage

# O que a fila chama para cada mensagem
MessageHandler = Callable[[IncomingMessage], Awaitable[None]]

# E o que chama para cada documento enviado
DocumentHandler = Callable[[uuid.UUID], Awaitable[None]]

MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 2.0


def retry_delay(attempt: int) -> float:
    """Espera crescente (2 s, 4 s, ...): dá tempo de uma falha passageira passar."""
    return float(BACKOFF_BASE_SECONDS**attempt)


class QueueUnavailableError(Exception):
    """A fila não aceitou a mensagem. Quem enviou deve tentar de novo."""


class TaskQueue(Protocol):
    async def enqueue(self, message: IncomingMessage) -> None:
        """Guarda a mensagem para ser processada depois.

        Pode entregar a mesma mensagem mais de uma vez: quem processa precisa
        ser idempotente.
        """
        ...

    async def enqueue_document(self, document_id: uuid.UUID) -> None:
        """Pede o processamento de um documento já guardado no banco."""
        ...
