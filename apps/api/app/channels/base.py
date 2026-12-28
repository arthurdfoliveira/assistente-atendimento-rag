"""Contrato que todo canal (Telegram, WhatsApp, chat web) implementa.

O resto do sistema, inclusive o agente, só enxerga `IncomingMessage` e
`Channel`. Nunca o formato de um canal específico.
"""

from collections.abc import Mapping
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict


class ChannelError(Exception):
    """O canal não entregou a mensagem. O texto nunca contém segredos."""


class IncomingMessage(BaseModel):
    """Mensagem recebida, já no formato neutro."""

    model_config = ConfigDict(frozen=True)

    channel: str
    # Id da entrega no canal. O canal reenvia com o mesmo id quando acha que
    # falhou, então ele é a chave de idempotência (sessão 3).
    external_id: str
    chat_id: str
    sender_name: str | None
    text: str

    @property
    def key(self) -> str:
        """Identifica a mensagem na fila e nos logs, sem expor o conteúdo."""
        return f"{self.channel}:{self.external_id}"


class Channel(Protocol):
    """Por onde a resposta chega ao cliente."""

    name: str

    async def send_text(self, chat_id: str, text: str) -> None:
        """Envia uma mensagem de texto para o chat. Levanta ChannelError se falhar."""
        ...


class WebhookChannel(Channel, Protocol):
    """Um canal de terceiros, que entrega as mensagens chamando a nossa API."""

    def verify(self, headers: Mapping[str, str], body: bytes) -> bool:
        """Confere se a requisição veio mesmo do canal.

        Recebe o corpo cru porque alguns canais (WhatsApp) assinam os bytes
        exatos do corpo. Outros (Telegram) usam só um header.
        """
        ...

    def parse(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        """Converte o payload do canal. O que não tratamos fica de fora.

        É uma lista porque alguns canais juntam várias mensagens em um envio.
        """
        ...
