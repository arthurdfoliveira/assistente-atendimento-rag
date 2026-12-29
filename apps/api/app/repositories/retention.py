"""Remoção do que passou do prazo de guarda."""

from datetime import datetime

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, BookingProposal, Conversation, Message, Slot


async def delete_older_than(session: AsyncSession, limit: datetime) -> int:
    """Devolve quantas conversas apagou. Mensagens e repasses vão junto com elas."""
    recent = exists().where(Message.conversation_id == Conversation.id, Message.created_at >= limit)
    removed = await session.scalars(
        delete(Conversation)
        .where(Conversation.created_at < limit, ~recent)
        .returning(Conversation.id)
    )
    count = len(removed.all())
    # As duas guardam o nome do cliente. A reserva fica até o horário dela passar
    await session.execute(delete(BookingProposal).where(BookingProposal.created_at < limit))
    past = select(Slot.id).where(Slot.starts_at < limit)
    await session.execute(delete(Booking).where(Booking.slot_id.in_(past)))
    return count
