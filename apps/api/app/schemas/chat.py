"""O que o chat do site recebe e envia. É público: nada interno pode aparecer aqui."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models import MessageRole
from app.services.messages import MAX_QUESTION_CHARS

ChatText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class ChatQuestion(BaseModel):
    # Criado pela página a cada mensagem nova. Repetir o mesmo não pergunta duas vezes
    id: uuid.UUID
    text: ChatText


class ChatMessage(BaseModel):
    # Nas mensagens do visitante, é o id que a página criou
    id: uuid.UUID
    role: MessageRole
    text: str
    created_at: datetime


class ChatState(BaseModel):
    business: str
    # O bot ainda vai responder: a página consulta mais rápido enquanto isso
    waiting: bool
    with_human: bool
    messages: list[ChatMessage]


class OpenSlot(BaseModel):
    resource: str
    # O que é: "aula experimental", "corte"
    label: str
    when: str
    vacancies: int
    # O que enviar para pedir este horário
    message: str


class BrandInfo(BaseModel):
    name: str
    color: str
    logo: str
    greeting: str
    suggestions: list[str]
