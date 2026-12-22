"""Fila no Redis com arq. O worker roda em outro processo (app/worker.py)."""

import json
from typing import Any

from arq import ArqRedis
from redis.asyncio import ConnectionPool
from redis.exceptions import RedisError

from app.channels.base import IncomingMessage
from app.queue.base import QueueUnavailableError

# Nome da função registrada em app/worker.py
JOB_NAME = "process_message"


def serialize(data: dict[str, Any]) -> bytes:
    # O padrão do arq é pickle, que executa código ao ser lido: quem conseguisse
    # escrever no Redis controlaria o worker. JSON só carrega dados.
    return json.dumps(data, default=str).encode()


def deserialize(data: bytes) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(data)
    return result


def create_redis(redis_url: str) -> ArqRedis:
    # Conecta só no primeiro uso, então a API sobe mesmo com o Redis fora. Os
    # tempos são curtos porque o canal está esperando a resposta do webhook.
    pool = ConnectionPool.from_url(redis_url, socket_connect_timeout=2, socket_timeout=5)
    return ArqRedis(pool, job_serializer=serialize, job_deserializer=deserialize)


class ArqQueue:
    def __init__(self, redis: ArqRedis) -> None:
        self._redis = redis

    async def enqueue(self, message: IncomingMessage) -> None:
        try:
            # Com o mesmo _job_id, o arq ignora a repetição. É só um primeiro
            # filtro: a garantia de verdade é a restrição UNIQUE do banco.
            await self._redis.enqueue_job(
                JOB_NAME,
                message.model_dump(mode="json"),
                _job_id=message.key,
            )
        except (RedisError, OSError) as error:
            raise QueueUnavailableError("Redis indisponível") from error
