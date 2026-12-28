"""Adaptador do Telegram (Bot API).

Documentação: https://core.telegram.org/bots/api
"""

import secrets
from collections.abc import Mapping
from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.channels.base import ChannelError, IncomingMessage

# O Telegram envia o secret_token do setWebhook neste header, em toda chamada
SECRET_HEADER = "x-telegram-bot-api-secret-token"  # noqa: S105 (nome do header, não segredo)
API_BASE = "https://api.telegram.org"


class TelegramError(ChannelError):
    """Falha ao falar com a API do Telegram. A mensagem nunca contém o token."""


# Só os campos que usamos. extra="ignore" porque o Telegram envia dezenas de
# campos e cria novos com o tempo: ignorar evita quebrar quando a API mudar.
class _TelegramModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class TelegramUser(_TelegramModel):
    first_name: str


class TelegramChat(_TelegramModel):
    id: int


class TelegramMessage(_TelegramModel):
    message_id: int
    chat: TelegramChat
    sender: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = None


class TelegramUpdate(_TelegramModel):
    update_id: int
    message: TelegramMessage | None = None


class TelegramChannel:
    name = "telegram"

    def __init__(
        self, bot_token: SecretStr, webhook_secret: SecretStr, http: httpx2.AsyncClient
    ) -> None:
        self._token = bot_token
        self._secret = webhook_secret
        self._http = http

    def verify(self, headers: Mapping[str, str], body: bytes) -> bool:
        received = headers.get(SECRET_HEADER)
        expected = self._secret.get_secret_value()
        # Defesa extra: segredo vazio nunca valida, mesmo que a config deixe passar
        if not received or not expected:
            return False
        # compare_digest leva o mesmo tempo para qualquer entrada. Com `==`, a
        # comparação para no primeiro caractere diferente, e medir o tempo de
        # resposta deixaria descobrir o segredo aos poucos (timing attack).
        return secrets.compare_digest(received.encode(), expected.encode())

    def parse(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        try:
            update = TelegramUpdate.model_validate(payload)
        except ValidationError:
            return []

        message = update.message
        if message is None or message.text is None:
            return []  # edição, sticker, foto, etc.: fora do MVP

        return [
            IncomingMessage(
                channel=self.name,
                external_id=str(update.update_id),
                chat_id=str(message.chat.id),
                sender_name=message.sender.first_name if message.sender else None,
                text=message.text,
            )
        ]

    async def send_text(self, chat_id: str, text: str) -> None:
        # A URL contém o token do bot: ela nunca vai para mensagem de erro nem log.
        url = f"{API_BASE}/bot{self._token.get_secret_value()}/sendMessage"
        try:
            response = await self._http.post(url, json={"chat_id": chat_id, "text": text})
        except httpx2.HTTPError:
            # `from None` corta o encadeamento: a exceção original carrega a URL.
            raise TelegramError("falha de rede ao chamar sendMessage") from None

        if response.is_error:
            raise TelegramError(f"sendMessage respondeu {response.status_code}")
