"""A ordem da conversa não pode depender do relógio."""

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels.base import IncomingMessage
from app.models import Message, Tenant
from app.repositories import conversations


async def test_relogio_que_volta_nao_troca_a_ordem(session: AsyncSession, tenant: Tenant) -> None:
    question = IncomingMessage(
        channel="web", external_id="1", chat_id="a", sender_name=None, text="sim"
    )
    conversation = await conversations.get_or_create_open(session, tenant.id, question)
    await conversations.add_incoming(session, conversation, question)
    # Como se o relógio tivesse voltado 5 segundos logo depois da pergunta
    await session.execute(
        update(Message).values(created_at=func.clock_timestamp() + timedelta(seconds=5))
    )

    conversations.add_reply(session, conversation, "Agendado!", None)
    await session.flush()
    human = await conversations.add_human_reply(session, conversation, "Oi!", "2")
    again = IncomingMessage(
        channel="web", external_id="3", chat_id="a", sender_name=None, text="valeu"
    )
    await conversations.add_incoming(session, conversation, again)

    ordered = await session.scalars(select(Message.content).order_by(Message.created_at))
    assert ordered.all() == ["sim", "Agendado!", "Oi!", "valeu"]
    assert human.created_at is not None
