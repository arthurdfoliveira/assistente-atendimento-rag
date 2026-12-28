"""Modelos do banco.

Importar todos aqui registra as tabelas em Base.metadata. O Alembic só enxerga
o que foi importado: um modelo esquecido nesta lista não gera migration.
"""

from app.models.base import Base
from app.models.conversation import Conversation, ConversationStatus, Message, MessageRole
from app.models.handoff import Handoff, HandoffReason
from app.models.knowledge import EMBEDDING_DIM, SEARCH_CONFIG, Chunk, Document, DocumentStatus
from app.models.scheduling import (
    Booking,
    BookingProposal,
    BookingStatus,
    ProposalAction,
    Resource,
    Slot,
)
from app.models.tenant import Tenant
from app.models.user import User

__all__ = [
    "EMBEDDING_DIM",
    "SEARCH_CONFIG",
    "Base",
    "Booking",
    "BookingProposal",
    "BookingStatus",
    "Chunk",
    "Conversation",
    "ConversationStatus",
    "Document",
    "DocumentStatus",
    "Handoff",
    "HandoffReason",
    "Message",
    "MessageRole",
    "ProposalAction",
    "Resource",
    "Slot",
    "Tenant",
    "User",
]
