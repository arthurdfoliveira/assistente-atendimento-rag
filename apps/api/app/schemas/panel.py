"""O que o painel recebe e envia. Os tipos do front são gerados a partir daqui."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import ConversationStatus, DocumentStatus, HandoffReason, MessageRole


class _FromModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    # O teto evita que alguém gaste nossa CPU com o hash de uma senha gigante
    password: str = Field(min_length=1, max_length=200)


class CurrentUser(BaseModel):
    name: str
    email: str
    business: str


class DocumentItem(BaseModel):
    id: uuid.UUID
    title: str
    filename: str
    status: DocumentStatus
    error: str | None
    chunks: int
    created_at: datetime
    # Documento do seed: a tela mostra, mas não apaga
    managed: bool


class ConversationItem(BaseModel):
    id: uuid.UUID
    channel: str
    customer_name: str | None
    status: ConversationStatus
    last_message: str
    last_message_at: datetime


class ConversationPage(BaseModel):
    items: list[ConversationItem]
    has_more: bool


class Source(BaseModel):
    title: str
    content: str


class MessageItem(_FromModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    model: str | None
    # De onde o bot tirou a resposta. Só o painel mostra
    sources: list[Source] | None
    created_at: datetime


class ConversationDetail(BaseModel):
    id: uuid.UUID
    channel: str
    customer_name: str | None
    status: ConversationStatus
    messages: list[MessageItem]


class HumanReply(BaseModel):
    # Criado pela tela a cada mensagem nova. Repetir o mesmo não envia duas vezes
    id: uuid.UUID
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class QueueItem(BaseModel):
    conversation_id: uuid.UUID
    channel: str
    customer_name: str | None
    # Vazio: o atendente entrou sem o cliente pedir
    reason: HandoffReason | None
    # Vazio: já respondido, esperando o cliente
    waiting_since: datetime | None
    # A última do cliente, e não a do bot
    last_message: str


class BookingItem(BaseModel):
    id: uuid.UUID
    starts_at: datetime
    resource: str
    label: str
    customer_name: str
    channel: str
    conversation_id: uuid.UUID | None


class BookingList(BaseModel):
    # O fuso do negócio: a tela mostra o horário de lá, e não o do computador
    timezone: str
    items: list[BookingItem]


class ChannelCount(BaseModel):
    channel: str
    conversations: int


class Overview(BaseModel):
    """O dia, no fuso do negócio."""

    conversations: int
    handed_off: int
    channels: list[ChannelCount]


class BotState(BaseModel):
    enabled: bool
