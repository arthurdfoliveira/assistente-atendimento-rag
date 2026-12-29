"""As duas filas cumprem o mesmo contrato, então passam pelos mesmos testes."""

import asyncio
import logging
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass

import pytest
from arq import func
from arq.worker import Worker

from app.channels.base import IncomingMessage
from app.core.logging import configure_logging
from app.queue import base
from app.queue.arq import JOB_NAME, ArqQueue, create_redis, deserialize, serialize
from app.queue.base import MAX_ATTEMPTS, QueueUnavailableError, TaskQueue
from app.queue.inprocess import InProcessQueue
from app.worker import process_message


def make_message(external_id: str = "1", text: str = "oi") -> IncomingMessage:
    return IncomingMessage(
        channel="telegram", external_id=external_id, chat_id="9", sender_name="Maria", text=text
    )


class Recorder:
    """Faz o papel de quem processa. Falha as primeiras `failures` vezes."""

    def __init__(self) -> None:
        self.calls: list[IncomingMessage] = []
        self.failures = 0

    async def __call__(self, message: IncomingMessage) -> None:
        self.calls.append(message)
        if len(self.calls) <= self.failures:
            raise RuntimeError("falha simulada")


@dataclass
class Harness:
    queue: TaskQueue
    handler: Recorder
    run: Callable[[], Awaitable[None]]  # processa tudo o que está na fila


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base, "BACKOFF_BASE_SECONDS", 0.01)


@pytest.fixture(params=["arq", "inprocess"])
async def harness(request: pytest.FixtureRequest) -> AsyncIterator[Harness]:
    handler = Recorder()
    if request.param == "inprocess":
        queue = InProcessQueue(handler)
        yield Harness(queue, handler, queue.drain)
        return

    redis = create_redis(request.getfixturevalue("redis_url"))
    await redis.flushdb()

    async def run() -> None:
        # burst: processa o que houver na fila e termina
        worker = Worker(
            functions=[func(process_message, name=JOB_NAME, max_tries=MAX_ATTEMPTS)],
            redis_pool=redis,
            burst=True,
            poll_delay=0.01,
            handle_signals=False,
            ctx={"handler": handler},
            job_serializer=serialize,
            job_deserializer=deserialize,
        )
        await worker.async_run()

    yield Harness(ArqQueue(redis), handler, run)
    await redis.aclose()


async def test_mensagem_chega_igual(harness: Harness) -> None:
    message = make_message(text="ação às 10h 🙂")

    await harness.queue.enqueue(message)
    await harness.run()

    assert harness.handler.calls == [message]


async def test_falha_passageira_e_tentada_de_novo(harness: Harness) -> None:
    harness.handler.failures = 1

    await harness.queue.enqueue(make_message())
    await harness.run()

    assert len(harness.handler.calls) == 2


async def test_desiste_depois_do_limite_sem_derrubar_a_fila(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    harness.handler.failures = MAX_ATTEMPTS

    await harness.queue.enqueue(make_message("1"))
    await harness.run()
    assert len(harness.handler.calls) == MAX_ATTEMPTS
    assert "mensagem abandonada: telegram:1" in caplog.text

    await harness.queue.enqueue(make_message("2"))
    await harness.run()
    assert harness.handler.calls[-1].external_id == "2"


async def test_conteudo_da_conversa_nao_vai_para_o_log(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    configure_logging()
    caplog.set_level(logging.INFO)
    harness.handler.failures = MAX_ATTEMPTS

    await harness.queue.enqueue(make_message(text="meu CPF é segredo"))
    await harness.run()

    assert "telegram:1" in caplog.text
    assert "segredo" not in caplog.text


async def test_redis_fora_do_ar_vira_erro_conhecido() -> None:
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))  # porta reservada, sem ninguém escutando
        redis = create_redis(f"redis://127.0.0.1:{reserved.getsockname()[1]}/0")
        async with asyncio.timeout(10):
            with pytest.raises(QueueUnavailableError):
                await ArqQueue(redis).enqueue(make_message())
        await redis.aclose()


async def test_conexao_derrubada_pelo_redis_nao_vira_erro(redis_url: str) -> None:
    redis, other = create_redis(redis_url), create_redis(redis_url)
    await redis.set("a", "1")
    # É o que o Redis gratuito faz com quem fica parado
    await other.execute_command("CLIENT", "KILL", "TYPE", "normal", "SKIPME", "yes")  # type: ignore[no-untyped-call]

    assert await redis.get("a") == b"1"
    await redis.aclose()
    await other.aclose()
