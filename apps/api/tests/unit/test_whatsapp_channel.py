"""O adaptador da Meta e o webhook dele. O exemplo segue a documentação oficial."""

import hashlib
import hmac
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
from app.channels.whatsapp import SIGNATURE_HEADER, WhatsAppChannel, WhatsAppError
from app.core.config import Settings
from app.core.logging import configure_logging
from app.main import create_app
from app.queue.base import QueueUnavailableError
from app.routers.deps import get_queue

TOKEN = "TOKEN-DE-TESTE"
APP_SECRET = "segredo-do-app"
VERIFY_TOKEN = "senha-inventada"
PHONE_ID = "7794189252778687"
URL = "/webhooks/whatsapp"


def make_channel(handler: Any = None, app_secret: str = APP_SECRET) -> WhatsAppChannel:
    transport = httpx2.MockTransport(handler or (lambda _: httpx2.Response(200, json={})))
    return WhatsAppChannel(
        access_token=SecretStr(TOKEN),
        phone_number_id=PHONE_ID,
        app_secret=SecretStr(app_secret),
        verify_token=SecretStr(VERIFY_TOKEN),
        http=httpx2.AsyncClient(transport=transport),
    )


def sign(body: bytes, secret: str = APP_SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {SIGNATURE_HEADER: f"sha256={digest}"}


def value_of(payload: dict[str, Any]) -> dict[str, Any]:
    value: dict[str, Any] = payload["entry"][0]["changes"][0]["value"]
    return value


# --- parse ---


def test_le_todas_as_mensagens_do_envio(whatsapp_textos: dict[str, Any]) -> None:
    first, second = make_channel().parse(whatsapp_textos)

    assert first == IncomingMessage(
        channel="whatsapp",
        external_id="wamid.UM",
        chat_id="5511999990000",
        sender_name="Maria",
        text="Oi",
    )
    assert (second.external_id, second.text) == ("wamid.DOIS", "Qual o horário?")


def test_quem_esconde_o_telefone_e_atendido_pelo_id_da_meta(
    whatsapp_textos: dict[str, Any],
) -> None:
    value = value_of(whatsapp_textos)
    del value["contacts"][0]["wa_id"]
    for message in value["messages"]:
        del message["from"]

    first, _ = make_channel().parse(whatsapp_textos)

    assert (first.chat_id, first.sender_name) == ("BR.13491208655302741918", "Maria")


def test_ignora_o_que_nao_e_texto_sem_perder_o_resto(whatsapp_textos: dict[str, Any]) -> None:
    messages = value_of(whatsapp_textos)["messages"]
    del messages[0]["text"]
    messages[0] |= {"type": "image", "image": {"id": "1"}}

    assert [item.external_id for item in make_channel().parse(whatsapp_textos)] == ["wamid.DOIS"]


def test_aviso_desconhecido_nao_derruba_as_mensagens(whatsapp_textos: dict[str, Any]) -> None:
    changes = whatsapp_textos["entry"][0]["changes"]
    changes.insert(0, {"field": "messages", "value": {"formato": "novo"}})
    changes.insert(0, {"field": "account_update", "value": {}})

    assert len(make_channel().parse(whatsapp_textos)) == 2


def test_ignora_avisos_de_entrega_e_outros_numeros(whatsapp_textos: dict[str, Any]) -> None:
    value = value_of(whatsapp_textos)
    value["metadata"]["phone_number_id"] = "outro"
    assert make_channel().parse(whatsapp_textos) == []

    value["metadata"]["phone_number_id"] = PHONE_ID
    del value["messages"]
    value["statuses"] = [{"id": "wamid.UM", "status": "delivered"}]
    assert make_channel().parse(whatsapp_textos) == []
    assert make_channel().parse({"entry": "estranho"}) == []


# --- assinatura ---


def test_assinatura_certa_passa_e_corpo_alterado_nao() -> None:
    channel = make_channel()

    assert channel.verify(sign(b'{"a":1}'), b'{"a":1}') is True
    assert channel.verify(sign(b'{"a":1}'), b'{"a":2}') is False
    assert channel.verify(sign(b"{}", secret="outro"), b"{}") is False
    assert channel.verify({}, b"{}") is False


def test_sem_segredo_nada_passa() -> None:
    # Assinar com segredo vazio é algo que qualquer um consegue fazer
    assert make_channel(app_secret="").verify(sign(b"{}", secret=""), b"{}") is False


# --- envio ---


@pytest.mark.parametrize(
    ("chat_id", "field"), [("5511999990000", "to"), ("BR.13491208655302741918", "recipient")]
)
async def test_envia_para_telefone_ou_id_da_meta(chat_id: str, field: str) -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json={})

    await make_channel(handler).send_text(chat_id, "olá")

    body = json.loads(requests[0].content)
    assert requests[0].url.path.endswith(f"/{PHONE_ID}/messages")
    assert requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert (body[field], body["text"]["body"]) == (chat_id, "olá")


async def test_erro_traz_o_codigo_sem_token_nem_telefone(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging()
    caplog.set_level(logging.DEBUG)
    error = {"error": {"code": 131030, "message": "5511999990000 not allowed"}}
    channel = make_channel(lambda _: httpx2.Response(400, json=error))

    with pytest.raises(WhatsAppError, match="400, código 131030") as exc_info:
        await channel.send_text("5511999990000", "olá")

    for text in (str(exc_info.value), caplog.text):
        assert TOKEN not in text
        assert "5511999990000" not in text


async def test_falha_de_rede_e_erro_sem_corpo_viram_erro_do_canal() -> None:
    def offline(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sem rede", request=request)

    with pytest.raises(WhatsAppError, match="rede"):
        await make_channel(offline).send_text("55", "olá")
    with pytest.raises(WhatsAppError, match="código desconhecido"):
        await make_channel(lambda _: httpx2.Response(502, text="<html>")).send_text("55", "olá")


# --- webhook ---


class FakeQueue:
    def __init__(self) -> None:
        self.messages: list[IncomingMessage] = []
        self.capacity = 10

    async def enqueue(self, message: IncomingMessage) -> None:
        if len(self.messages) >= self.capacity:
            raise QueueUnavailableError
        self.messages.append(message)

    async def enqueue_document(self, document_id: UUID) -> None:
        raise NotImplementedError


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(queue: FakeQueue) -> Iterator[TestClient]:
    app = create_app(
        Settings(
            app_env="test",
            queue_backend="arq",
            whatsapp_access_token=TOKEN,
            whatsapp_phone_number_id=PHONE_ID,
            whatsapp_app_secret=APP_SECRET,
            whatsapp_verify_token=VERIFY_TOKEN,
        )
    )
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


def test_webhook_enfileira_tudo_o_que_foi_assinado(
    client: TestClient, queue: FakeQueue, whatsapp_textos: dict[str, Any]
) -> None:
    body = json.dumps(whatsapp_textos).encode()

    assert client.post(URL, content=body).status_code == 401
    assert queue.messages == []

    response = client.post(URL, content=body, headers=sign(body))
    assert response.json() == {"status": "accepted"}
    assert [item.key for item in queue.messages] == ["whatsapp:wamid.UM", "whatsapp:wamid.DOIS"]


def test_fila_que_cai_no_meio_pede_reenvio(
    client: TestClient, queue: FakeQueue, whatsapp_textos: dict[str, Any]
) -> None:
    body = json.dumps(whatsapp_textos).encode()
    queue.capacity = 1

    assert client.post(URL, content=body, headers=sign(body)).status_code == 503


@pytest.mark.parametrize(
    ("mode", "token", "status"),
    [
        ("subscribe", VERIFY_TOKEN, 200),
        ("subscribe", "errada", 403),
        ("subscribe", "", 403),
        ("outro", VERIFY_TOKEN, 403),
    ],
)
def test_cadastro_do_webhook_devolve_o_desafio(
    client: TestClient, mode: str, token: str, status: int
) -> None:
    params = {"hub.mode": mode, "hub.verify_token": token, "hub.challenge": "1158201444"}

    response = client.get(URL, params=params)

    assert response.status_code == status
    assert (response.text == "1158201444") is (status == 200)


def test_canal_incompleto_fica_desligado() -> None:
    settings = Settings(
        app_env="test",
        queue_backend="arq",
        whatsapp_access_token=TOKEN,
        whatsapp_phone_number_id=PHONE_ID,
        whatsapp_app_secret="",
        whatsapp_verify_token=VERIFY_TOKEN,
    )
    with TestClient(create_app(settings)) as client:
        assert client.post(URL, content=b"{}").status_code == 503
        assert client.get(URL).status_code == 503
