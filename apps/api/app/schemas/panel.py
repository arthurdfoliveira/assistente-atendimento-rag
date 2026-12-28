"""O que o painel recebe e envia. Os tipos do front são gerados a partir daqui."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import ConversationStatus, DocumentStatus, MessageRole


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


class MessageItem(_FromModel):
    id: uuid.UUID
    role: MessageRole
    content: str
    model: str | None
    created_at: datetime


class ConversationDetail(BaseModel):
    id: uuid.UUID
    channel: str
    customer_name: str | None
    status: ConversationStatus
    messages: list[MessageItem]
