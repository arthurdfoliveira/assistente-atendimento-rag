import json
import logging
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from app.channels.telegram import SECRET_HEADER, TelegramChannel, TelegramError
from app.core.logging import configure_logging

TOKEN = "123456:TOKEN-DE-TESTE"
SECRET = "segredo-de-teste"


def make_channel(handler: Any = None) -> TelegramChannel:
    transport = httpx2.MockTransport(handler or (lambda _: httpx2.Response(200, json={"ok": True})))
    return TelegramChannel(
        bot_token=SecretStr(TOKEN),
        webhook_secret=SecretStr(SECRET),
        http=httpx2.AsyncClient(transport=transport),
    )


# --- parse ---


def test_parse_mensagem_de_texto(telegram_texto: dict[str, Any]) -> None:
    message = make_channel().parse(telegram_texto)

    assert message is not None
    assert message.channel == "telegram"
    assert message.external_id == "712345678"
    assert message.chat_id == "987654321"
    assert message.sender_name == "Maria"
    assert message.text == "Oi, qual o horário de funcionamento?"


def test_parse_ignora_sticker(telegram_sticker: dict[str, Any]) -> None:
    assert make_channel().parse(telegram_sticker) is None


def test_parse_ignora_update_sem_mensagem() -> None:
    # Ex.: edited_message, callback_query: tipos que não tratamos
    assert make_channel().parse({"update_id": 1, "edited_message": {}}) is None


def test_parse_ignora_payload_desconhecido() -> None:
    assert make_channel().parse({"qualquer": "coisa"}) is None


# --- verify ---


def test_verify_aceita_segredo_correto() -> None:
    assert make_channel().verify({SECRET_HEADER: SECRET}, b"{}") is True


def test_verify_rejeita_segredo_errado() -> None:
    assert make_channel().verify({SECRET_HEADER: "errado"}, b"{}") is False


def test_verify_rejeita_header_ausente() -> None:
    assert make_channel().verify({}, b"{}") is False


def test_verify_rejeita_header_vazio_mesmo_com_segredo_vazio() -> None:
    channel = TelegramChannel(
        bot_token=SecretStr(TOKEN),
        webhook_secret=SecretStr(""),
        http=httpx2.AsyncClient(),
    )

    assert channel.verify({SECRET_HEADER: ""}, b"{}") is False


# --- send_text ---


async def test_send_text_chama_send_message() -> None:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json={"ok": True})

    await make_channel(handler).send_text("987654321", "olá")

    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert requests[0].url.path == f"/bot{TOKEN}/sendMessage"
    assert json.loads(requests[0].content) == {"chat_id": "987654321", "text": "olá"}


async def test_token_nao_aparece_nos_logs(caplog: pytest.LogCaptureFixture) -> None:
    configure_logging()
    caplog.set_level(logging.DEBUG)

    await make_channel().send_text("987654321", "olá")

    assert TOKEN not in caplog.text


async def test_send_text_erro_nao_vaza_token() -> None:
    channel = make_channel(lambda _: httpx2.Response(400, json={"ok": False}))

    with pytest.raises(TelegramError) as exc_info:
        await channel.send_text("987654321", "olá")

    assert TOKEN not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


async def test_send_text_falha_de_rede_nao_vaza_token() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sem rede", request=request)

    with pytest.raises(TelegramError) as exc_info:
        await make_channel(handler).send_text("987654321", "olá")

    assert TOKEN not in str(exc_info.value)
    assert exc_info.value.__cause__ is None
