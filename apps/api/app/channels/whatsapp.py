"""Adaptador da WhatsApp Cloud API, da Meta.

Documentação: https://developers.facebook.com/documentation/business-messaging/whatsapp
"""

import hashlib
import hmac
import secrets
from collections.abc import Mapping
from contextlib import suppress
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.channels.base import ChannelError, IncomingMessage

SIGNATURE_HEADER = "x-hub-signature-256"
API_BASE = "https://graph.facebook.com/v23.0"

SANDBOX_BASE = "https://waba-sandbox.360dialog.io/v1"
# A rota tira o código do endereço e o entrega aqui, para o canal conferir
SANDBOX_CODE_HEADER = "x-sandbox-code"
# Recusas que não passam sozinhas
SANDBOX_REFUSALS = {
    401: "chave inválida",
    403: "este não é o celular que pediu a chave",
    429: "acabaram os 25 envios de teste",
}


class WhatsAppError(ChannelError):
    """Falha ao falar com a API da Meta. A mensagem nunca contém o token."""


# Só os campos que usamos, como no Telegram
class _MetaModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Profile(_MetaModel):
    name: str | None = None


class _Contact(_MetaModel):
    profile: _Profile = _Profile()
    wa_id: str | None = None
    user_id: str | None = None


class _Text(_MetaModel):
    body: str


class _Message(_MetaModel):
    id: str
    # O telefone. Falta quando a pessoa usa nome de usuário; aí só vem o id da Meta
    phone: str | None = Field(default=None, alias="from")
    user_id: str | None = Field(default=None, alias="from_user_id")
    text: _Text | None = None

    @property
    def sender(self) -> str | None:
        return self.phone or self.user_id


class _Metadata(_MetaModel):
    phone_number_id: str


class _Value(_MetaModel):
    metadata: _Metadata | None = None  # o ambiente de testes da 360dialog não manda
    contacts: list[_Contact] = []
    messages: list[_Message] = []  # vazio nos avisos de "entregue" e "lido"


class _Change(_MetaModel):
    # Cada tipo de aviso tem um formato. Validar um por um evita que um desconhecido
    # derrube as mensagens que vieram no mesmo envio.
    field: str = ""
    value: dict[str, Any] = {}


class _Entry(_MetaModel):
    changes: list[_Change] = []


class _Payload(_MetaModel):
    entry: list[_Entry] = []


class WhatsAppChannel:
    name = "whatsapp"

    def __init__(
        self,
        access_token: SecretStr,
        phone_number_id: str,
        app_secret: SecretStr,
        verify_token: SecretStr,
        http: httpx2.AsyncClient,
    ) -> None:
        self._token = access_token
        self._phone_number_id = phone_number_id
        self._app_secret = app_secret
        self._verify_token = verify_token
        self._http = http

    def accepts_subscription(self, mode: str, token: str) -> bool:
        """Ao cadastrar o webhook, a Meta pergunta se este endereço é mesmo nosso."""
        expected = self._verify_token.get_secret_value()
        return (
            mode == "subscribe"
            and bool(expected)
            and secrets.compare_digest(token.encode(), expected.encode())
        )

    def verify(self, headers: Mapping[str, str], body: bytes) -> bool:
        """Confere a assinatura HMAC do corpo.

        A Meta e nós conhecemos o app secret, que nunca viaja. Ela mistura o segredo com o
        corpo e manda o resultado; se o nosso cálculo der igual, a mensagem veio dela e não
        foi alterada. Precisa ser o corpo cru: remontar o JSON mudaria os bytes.
        """
        secret = self._app_secret.get_secret_value()
        received = headers.get(SIGNATURE_HEADER)
        if not received or not secret:
            return False
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(received.encode(), expected.encode())

    def parse(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        return [
            message
            for value in _message_changes(payload)
            # Uma conta pode ter vários números, e só um é o deste negócio
            if value.metadata and value.metadata.phone_number_id == self._phone_number_id
            for message in _texts(value)
        ]

    async def send_text(self, chat_id: str, text: str) -> None:
        try:
            response = await self._http.post(
                f"{API_BASE}/{self._phone_number_id}/messages",
                headers={"Authorization": f"Bearer {self._token.get_secret_value()}"},
                json=_text_body(chat_id, text),
            )
        except httpx2.HTTPError:
            raise WhatsAppError("falha de rede ao enviar a mensagem") from None

        if response.is_error:
            raise WhatsAppError(
                f"a Meta respondeu {response.status_code}, código {_error_code(response)}"
            )


class WhatsAppSandboxChannel:
    """O WhatsApp pelo ambiente de testes da 360dialog, parceira da Meta.

    Fala só com o celular de quem pediu a chave, e com 25 envios no total. Serve para
    testar sem uma empresa verificada, que a Meta exige no número dela.
    """

    name = WhatsAppChannel.name

    def __init__(self, api_key: SecretStr, http: httpx2.AsyncClient) -> None:
        self._api_key = api_key
        self._http = http
        self._refusal: str | None = None

    def verify(self, headers: Mapping[str, str], body: bytes) -> bool:
        """Sem assinatura: quem prova a origem é o código secreto no endereço."""
        expected = sandbox_path_secret(self._api_key)
        received = headers.get(SANDBOX_CODE_HEADER, "")
        return secrets.compare_digest(received.encode(), expected.encode())

    def parse(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        return [message for value in _message_changes(payload) for message in _texts(value)]

    async def send_text(self, chat_id: str, text: str) -> None:
        # Até envio recusado gasta um dos 25, e a fila tenta de novo quando falha
        if self._refusal:
            raise WhatsAppError(self._refusal)
        try:
            response = await self._http.post(
                f"{SANDBOX_BASE}/messages",
                headers={"D360-API-KEY": self._api_key.get_secret_value()},
                json=_text_body(chat_id, text),
            )
        except httpx2.HTTPError:
            raise WhatsAppError("falha de rede ao enviar a mensagem") from None

        if reason := SANDBOX_REFUSALS.get(response.status_code):
            self._refusal = f"a 360dialog recusou: {reason}"
            raise WhatsAppError(self._refusal)
        if response.is_error:
            raise WhatsAppError(f"a 360dialog respondeu {response.status_code}")


def sandbox_path_secret(api_key: SecretStr) -> str:
    """O código do endereço do webhook, calculado da chave.

    Assim há uma linha só no `.env`, e o endereço não revela a chave, porque o HMAC não
    tem volta.
    """
    key = api_key.get_secret_value().encode()
    return hmac.new(key, b"webhook do whatsapp", hashlib.sha256).hexdigest()


def _message_changes(payload: dict[str, Any]) -> list[_Value]:
    try:
        entries = _Payload.model_validate(payload).entry
    except ValidationError:
        return []
    values = []
    for change in (change for entry in entries for change in entry.changes):
        if change.field == "messages":
            with suppress(ValidationError):
                values.append(_Value.model_validate(change.value))
    return values


def _texts(value: _Value) -> list[IncomingMessage]:
    names = {
        key: contact.profile.name
        for contact in value.contacts
        for key in (contact.wa_id, contact.user_id)
        if key
    }
    # Um só contato é o remetente, mesmo que o número venha escrito de outro jeito
    only = value.contacts[0].profile.name if len(value.contacts) == 1 else None
    return [
        IncomingMessage(
            channel=WhatsAppChannel.name,
            external_id=message.id,
            chat_id=message.sender,
            sender_name=names.get(message.sender) or only,
            text=message.text.body,
        )
        for message in value.messages
        if message.text and message.sender  # áudio, foto e figurinha: fora do MVP
    ]


def _text_body(chat_id: str, text: str) -> dict[str, Any]:
    # Telefone tem só dígitos; o id da Meta tem letras e vai em outro campo
    recipient = {"to": chat_id} if chat_id.isdigit() else {"recipient": chat_id}
    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        **recipient,
        "type": "text",
        "text": {"body": text},
    }


def _error_code(response: httpx2.Response) -> str:
    """O número do erro da Meta, que diz o motivo (190: token vencido; 131030: celular
    fora da lista de teste). O texto fica de fora, porque pode citar o telefone."""
    try:
        return str(int(response.json()["error"]["code"]))
    except (ValueError, KeyError, TypeError):
        return "desconhecido"
