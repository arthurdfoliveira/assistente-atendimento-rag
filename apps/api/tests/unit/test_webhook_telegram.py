"""Webhook do Telegram de ponta a ponta, sem rede.

O canal usado é o TelegramChannel real, mas com um transporte HTTP falso
(MockTransport) que só registra o que seria enviado ao Telegram.
"""

import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.channels.telegram import SECRET_HEADER, TelegramChannel
from app.core.config import Settings
from app.main import create_app
from app.routers.webhooks import get_telegram_channel

TOKEN = "123456:TOKEN-DE-TESTE"
SECRET = "segredo-de-teste"
URL = "/webhooks/telegram"


@pytest.fixture
def enviados() -> list[httpx2.Request]:
    """Requisições que o bot teria feito à API do Telegram."""
    return []


@pytest.fixture
def client(enviados: list[httpx2.Request]) -> Iterator[TestClient]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        enviados.append(request)
        return httpx2.Response(200, json={"ok": True})

    channel = TelegramChannel(
        bot_token=SecretStr(TOKEN),
        webhook_secret=SecretStr(SECRET),
        http=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    app = create_app(Settings(app_env="test"))
    app.dependency_overrides[get_telegram_channel] = lambda: channel
    with TestClient(app) as test_client:
        yield test_client


def test_mensagem_de_texto_recebe_eco(
    client: TestClient, enviados: list[httpx2.Request], telegram_texto: dict[str, Any]
) -> None:
    response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "accepted"}
    assert len(enviados) == 1
    assert json.loads(enviados[0].content) == {
        "chat_id": "987654321",
        "text": "Oi, qual o horário de funcionamento?",
    }


def test_segredo_errado_retorna_401(
    client: TestClient, enviados: list[httpx2.Request], telegram_texto: dict[str, Any]
) -> None:
    response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: "errado"})

    assert response.status_code == 401
    assert enviados == []


def test_sem_segredo_retorna_401(
    client: TestClient, enviados: list[httpx2.Request], telegram_texto: dict[str, Any]
) -> None:
    response = client.post(URL, json=telegram_texto)

    assert response.status_code == 401
    assert enviados == []


def test_sticker_e_ignorado_com_200(
    client: TestClient, enviados: list[httpx2.Request], telegram_sticker: dict[str, Any]
) -> None:
    # 200 e não erro: com erro, o Telegram reenviaria o mesmo update por horas
    response = client.post(URL, json=telegram_sticker, headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert enviados == []


def test_corpo_que_nao_e_json_e_ignorado_com_200(
    client: TestClient, enviados: list[httpx2.Request]
) -> None:
    response = client.post(URL, content=b"isso nao e json", headers={SECRET_HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}
    assert enviados == []


def test_token_nao_aparece_nos_logs(
    client: TestClient, telegram_texto: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    client.post(URL, json=telegram_texto, headers={SECRET_HEADER: SECRET})

    assert TOKEN not in caplog.text


@pytest.mark.parametrize("token", [None, ""])
def test_telegram_nao_configurado_retorna_503(
    token: str | None, telegram_texto: dict[str, Any]
) -> None:
    settings = Settings(
        app_env="test",
        telegram_bot_token=token,
        telegram_webhook_secret="",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        # Mesmo um header vazio, que "bateria" com um segredo vazio, não passa
        response = client.post(URL, json=telegram_texto, headers={SECRET_HEADER: ""})

    assert response.status_code == 503
