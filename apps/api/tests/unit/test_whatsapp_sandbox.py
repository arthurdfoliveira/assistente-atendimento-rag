"""O ambiente de testes da 360dialog. Os exemplos seguem a documentação dela."""

import json
import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.channels.base import IncomingMessage
from app.channels.whatsapp import (
    SANDBOX_CODE_HEADER,
    WhatsAppError,
    WhatsAppSandboxChannel,
    sandbox_path_secret,
)
from app.core.config import Settings
from app.core.logging import configure_logging
from app.main import create_app
from app.routers.deps import get_queue
from scripts.set_whatsapp_sandbox_webhook import ATTEMPTS, register, wait_until_published

KEY = SecretStr("CHAVE-DE-TESTE")
PATH = "/webhooks/whatsapp/sandbox/"
URL = PATH + sandbox_path_secret(KEY)
MESSAGE: dict[str, Any] = {
    "entry": [
        {
            "changes": [
                {
                    "field": "messages",
                    "value": {
                        "contacts": [{"profile": {"name": "Maria"}, "wa_id": "5511999990000"}],
                        "messages": [
                            {
                                "from": "5511999990000",
                                "id": "wamid.UM",
                                "timestamp": "1591955533",
                                "type": "text",
                                "text": {"body": "Oi"},
                            }
                        ],
                    },
                }
            ]
        }
    ]
}


def make_channel(*statuses: int) -> tuple[WhatsAppSandboxChannel, list[httpx2.Request]]:
    """Um canal que recebe estas respostas em sequência, e a lista do que ele enviou."""
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(statuses[len(requests) - 1], json={})

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return WhatsAppSandboxChannel(KEY, http), requests


async def test_envia_com_a_chave_no_cabecalho() -> None:
    channel, requests = make_channel(201)

    await channel.send_text("5511999990000", "olá")

    assert str(requests[0].url) == "https://waba-sandbox.360dialog.io/v1/messages"
    assert requests[0].headers["d360-api-key"] == KEY.get_secret_value()
    body = json.loads(requests[0].content)
    assert (body["to"], body["text"]["body"]) == ("5511999990000", "olá")


@pytest.mark.parametrize("status", [401, 403, 429])
async def test_recusa_definitiva_nao_gasta_outro_envio(status: int) -> None:
    channel, requests = make_channel(status)

    for _ in range(3):
        with pytest.raises(WhatsAppError, match="recusou") as exc_info:
            await channel.send_text("5511999990000", "olá")
        assert KEY.get_secret_value() not in str(exc_info.value)

    assert len(requests) == 1


async def test_falha_passageira_pode_ser_repetida() -> None:
    channel, requests = make_channel(502, 201)

    with pytest.raises(WhatsAppError, match="502"):
        await channel.send_text("5511999990000", "olá")
    await channel.send_text("5511999990000", "olá")

    assert len(requests) == 2


def test_codigo_do_endereco_nao_revela_a_chave() -> None:
    secret = sandbox_path_secret(KEY)

    assert KEY.get_secret_value() not in secret
    assert secret != sandbox_path_secret(SecretStr("outra"))
    channel, _ = make_channel()
    assert channel.verify({SANDBOX_CODE_HEADER: secret}, b"") is True
    assert channel.verify({}, b"") is False


# --- webhook ---


class FakeQueue:
    def __init__(self) -> None:
        self.messages: list[IncomingMessage] = []

    async def enqueue(self, message: IncomingMessage) -> None:
        self.messages.append(message)

    async def enqueue_document(self, document_id: UUID) -> None:
        raise NotImplementedError


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(queue: FakeQueue) -> Iterator[TestClient]:
    settings = Settings(
        app_env="test", queue_backend="arq", whatsapp_sandbox_key=KEY.get_secret_value()
    )
    app = create_app(settings)
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


def test_recebe_so_pelo_endereco_secreto(client: TestClient, queue: FakeQueue) -> None:
    assert client.post(PATH + "errado", json=MESSAGE).status_code == 401
    # O cabeçalho não substitui o código do endereço, nem abre a rota oficial
    forged = {SANDBOX_CODE_HEADER: sandbox_path_secret(KEY)}
    assert client.post(PATH + "errado", json=MESSAGE, headers=forged).status_code == 401
    assert client.post("/webhooks/whatsapp", json=MESSAGE, headers=forged).status_code == 404
    assert queue.messages == []

    assert client.post(URL, json=MESSAGE).json() == {"status": "accepted"}
    assert queue.messages == [
        IncomingMessage(
            channel="whatsapp",
            external_id="wamid.UM",
            chat_id="5511999990000",
            sender_name="Maria",
            text="Oi",
        )
    ]


def test_aviso_de_leitura_e_ignorado(client: TestClient, queue: FakeQueue) -> None:
    status = {"statuses": [{"id": "wamid.UM", "recipient_id": "55", "status": "read"}]}
    payload = {"entry": [{"changes": [{"field": "messages", "value": status}]}]}

    assert client.post(URL, json=payload).json() == {"status": "ignored"}
    assert queue.messages == []


def test_sem_a_chave_a_rota_de_testes_nao_abre() -> None:
    with TestClient(create_app(Settings(app_env="test", queue_backend="arq"))) as client:
        assert client.post(URL, json=MESSAGE).status_code == 503


def test_codigo_nao_aparece_no_log_de_acesso(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging()
    caplog.set_level(logging.INFO)

    # O mesmo formato que o uvicorn usa
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1", "POST", URL, "1.1", 200
    )

    assert sandbox_path_secret(KEY) not in caplog.text
    assert "/webhooks/whatsapp/sandbox/***" in caplog.text


# --- comando que registra o endereço ---


@pytest.mark.parametrize(("status", "error"), [(200, None), (401, "chave inválida"), (500, "500")])
def test_registro_do_endereco(status: int, error: str | None) -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(status, json={})

    with httpx2.Client(transport=httpx2.MockTransport(handler)) as http:
        result = register(http, KEY, "https://exemplo.trycloudflare.com")

    assert json.loads(requests[0].content) == {"url": f"https://exemplo.trycloudflare.com{URL}"}
    if error is None:
        assert result is None
    else:
        assert result is not None
        assert error in result
        assert sandbox_path_secret(KEY) not in result


@pytest.mark.parametrize(
    ("answers", "published", "calls"),
    [
        ([{"Status": 3}, None, {"Answer": [{"data": "104.16.0.1"}]}], True, 3),
        ([{"Status": 3}], False, ATTEMPTS),
    ],
)
def test_espera_o_tunel_existir(
    answers: list[dict[str, Any] | None], published: bool, calls: int
) -> None:
    hosts: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        answer = answers[min(len(hosts), len(answers) - 1)]
        hosts.append(request.url.params["name"])
        if answer is None:
            raise httpx2.ConnectError("sem rede", request=request)
        return httpx2.Response(200, json=answer)

    with httpx2.Client(transport=httpx2.MockTransport(handler)) as http:
        url = "https://exemplo.trycloudflare.com"
        assert wait_until_published(http, url, sleep=lambda _: None) is published

    assert hosts == ["exemplo.trycloudflare.com"] * calls
