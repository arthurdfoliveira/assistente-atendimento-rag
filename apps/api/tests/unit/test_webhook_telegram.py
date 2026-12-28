"""O webhook valida e enfileira. A fila aqui é falsa e só guarda o que recebe."""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.channels.base import IncomingMessage
from app.channels.telegram import SECRET_HEADER
from app.core.config import Settings
from app.main import create_app
from app.queue.base import QueueUnavailableError
from app.routers.deps import get_queue

SECRET = "segredo-de-teste"
URL = "/webhooks/telegram"


class FakeQueue:
    def __init__(self) -> None:
        self.messages: list[IncomingMessage] = []
        self.available = True

    async def enqueue(self, message: IncomingMessage) -> None:
        if not self.available:
            raise QueueUnavailableError
        self.messages.append(message)

    async def enqueue_document(self, document_id: UUID) -> None:
        raise NotImplementedError


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(queue: FakeQueue) -> Iterator[TestClient]:
    settings = Settings(
        app_env="test",
        queue_backend="arq",
        telegram_bot_token="123456:TOKEN-DE-TESTE",
        telegram_webhook_secret=SECRET,
    )
    app = create_app(settings)
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


def test_mensagem_de_texto_vai_para_a_fila(
    client: TestClient, queue: FakeQueue, telegram_texto: dict[str, Any]
) -> None:
    response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "accepted"}
    assert [message.key for message in queue.messages] == ["telegram:712345678"]
    assert queue.messages[0].text == "Oi, qual o horário de funcionamento?"


@pytest.mark.parametrize("headers", [{SECRET_HEADER: "errado"}, {}])
def test_origem_invalida_retorna_401(
    client: TestClient, queue: FakeQueue, telegram_texto: dict[str, Any], headers: dict[str, str]
) -> None:
    response = client.post(URL, json=telegram_texto, headers=headers)

    assert response.status_code == 401
    assert queue.messages == []


def test_sticker_e_ignorado_com_200(
    client: TestClient, queue: FakeQueue, telegram_sticker: dict[str, Any]
) -> None:
    # 200 e não erro: com erro, o Telegram reenviaria o mesmo update por horas
    response = client.post(URL, json=telegram_sticker, headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert queue.messages == []


def test_corpo_que_nao_e_json_e_ignorado_com_200(client: TestClient, queue: FakeQueue) -> None:
    response = client.post(URL, content=b"isso nao e json", headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert queue.messages == []


def test_fila_fora_do_ar_retorna_503_para_o_canal_reenviar(
    client: TestClient, queue: FakeQueue, telegram_texto: dict[str, Any]
) -> None:
    queue.available = False

    response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: SECRET})

    assert response.status_code == 503


@pytest.mark.parametrize("token", [None, ""])
def test_telegram_nao_configurado_retorna_503(
    token: str | None, telegram_texto: dict[str, Any]
) -> None:
    settings = Settings(
        app_env="test",
        queue_backend="arq",
        telegram_bot_token=token,
        telegram_webhook_secret="",
    )

    with TestClient(create_app(settings)) as client:
        # Mesmo um header vazio, que "bateria" com um segredo vazio, não passa
        response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: ""})

    assert response.status_code == 503
