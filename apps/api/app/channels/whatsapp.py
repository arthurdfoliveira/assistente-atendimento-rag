"""Adaptador da WhatsApp Cloud API, da Meta.

Documentação: https://developers.facebook.com/documentation/business-messaging/whatsapp
"""

import hashlib
import hmac
import secrets
from collections.abc import Mapping
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.channels.base import ChannelError, IncomingMessage

SIGNATURE_HEADER = "x-hub-signature-256"
API_BASE = "https://graph.facebook.com/v23.0"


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
    metadata: _Metadata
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
        try:
            entries = _Payload.model_validate(payload).entry
        except ValidationError:
            return []
        return [
            message
            for entry in entries
            for change in entry.changes
            if change.field == "messages"
            for message in self._parse_change(change.value)
        ]

    def _parse_change(self, raw: dict[str, Any]) -> list[IncomingMessage]:
        try:
            value = _Value.model_validate(raw)
        except ValidationError:
            return []
        # Uma conta pode ter vários números, e só um é o deste negócio
        if value.metadata.phone_number_id != self._phone_number_id:
            return []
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
                channel=self.name,
                external_id=message.id,
                chat_id=message.sender,
                sender_name=names.get(message.sender) or only,
                text=message.text.body,
            )
            for message in value.messages
            if message.text and message.sender  # áudio, foto e figurinha: fora do MVP
        ]

    async def send_text(self, chat_id: str, text: str) -> None:
        # Telefone tem só dígitos; o id da Meta tem letras e vai em outro campo
        recipient = {"to": chat_id} if chat_id.isdigit() else {"recipient": chat_id}
        try:
            response = await self._http.post(
                f"{API_BASE}/{self._phone_number_id}/messages",
                headers={"Authorization": f"Bearer {self._token.get_secret_value()}"},
                json={
                    "messaging_product": "whatsapp",
                    "recipient_type": "individual",
                    **recipient,
                    "type": "text",
                    "text": {"body": text},
                },
            )
        except httpx2.HTTPError:
            raise WhatsAppError("falha de rede ao enviar a mensagem") from None

        if response.is_error:
            raise WhatsAppError(
                f"a Meta respondeu {response.status_code}, código {_error_code(response)}"
            )


def _error_code(response: httpx2.Response) -> str:
    """O número do erro da Meta, que diz o motivo (190: token vencido; 131030: celular
    fora da lista de teste). O texto fica de fora, porque pode citar o telefone."""
    try:
        return str(int(response.json()["error"]["code"]))
    except (ValueError, KeyError, TypeError):
        return "desconhecido"
