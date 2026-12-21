from typing import Literal

from pydantic import BaseModel


class WebhookAck(BaseModel):
    """Resposta do webhook: o canal só precisa saber que recebemos."""

    status: Literal["accepted", "ignored"]
