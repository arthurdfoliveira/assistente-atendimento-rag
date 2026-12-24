import uuid

from sqlalchemy import func, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, ConversationStatus, Handoff, HandoffReason


async def start(session: AsyncSession, conversation: Conversation, reason: HandoffReason) -> None:
    """Passa a conversa para um humano. Repetir não cria outro pedido."""
    conversation.status = ConversationStatus.HUMAN
    await session.execute(
        insert(Handoff)
        .values(tenant_id=conversation.tenant_id, conversation_id=conversation.id, reason=reason)
        .on_conflict_do_nothing(
            index_elements=["conversation_id"], index_where=text("resolved_at IS NULL")
        )
    )


async def finish(session: AsyncSession, conversation: Conversation) -> None:
    """Devolve a conversa ao bot."""
    conversation.status = ConversationStatus.BOT
    await _resolve(session, conversation.id)


async def _resolve(session: AsyncSession, conversation_id: uuid.UUID) -> None:
    await session.execute(
        update(Handoff)
        .where(Handoff.conversation_id == conversation_id, Handoff.resolved_at.is_(None))
        .values(resolved_at=func.now())
    )
