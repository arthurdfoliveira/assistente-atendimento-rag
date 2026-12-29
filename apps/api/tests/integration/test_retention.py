from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Booking,
    BookingProposal,
    Conversation,
    Message,
    MessageRole,
    ProposalAction,
    Resource,
    Slot,
    Tenant,
)
from app.repositories import retention

NOW = datetime(2027, 1, 20, tzinfo=UTC)
LIMIT = NOW - timedelta(days=7)
OLD, RECENT = NOW - timedelta(days=30), NOW - timedelta(days=1)


async def add_conversation(
    session: AsyncSession, tenant: Tenant, chat: str, started: datetime, *messages: datetime
) -> None:
    conversation = Conversation(
        tenant_id=tenant.id, channel="web", external_chat_id=chat, created_at=started
    )
    session.add(conversation)
    await session.flush()
    session.add_all(
        Message(
            tenant_id=tenant.id,
            conversation_id=conversation.id,
            channel="web",
            role=MessageRole.CUSTOMER,
            content="oi",
            created_at=at,
        )
        for at in messages
    )


async def test_apaga_so_as_conversas_paradas(session: AsyncSession, tenant: Tenant) -> None:
    await add_conversation(session, tenant, "parada", OLD, OLD)
    await add_conversation(session, tenant, "vazia", OLD)
    await add_conversation(session, tenant, "antiga-mas-em-uso", OLD, OLD, RECENT)
    await add_conversation(session, tenant, "nova", RECENT, RECENT)
    await session.flush()

    assert await retention.delete_older_than(session, LIMIT) == 2

    chats = await session.scalars(select(Conversation.external_chat_id))
    assert set(chats) == {"antiga-mas-em-uso", "nova"}
    # As mensagens da conversa em uso ficam todas, para o histórico fazer sentido
    assert await session.scalar(select(func.count(Message.id))) == 3


async def test_reserva_fica_ate_o_horario_passar(session: AsyncSession, tenant: Tenant) -> None:
    resource = Resource(tenant_id=tenant.id, type="corte", name="João", capacity=1, details={})
    session.add(resource)
    await session.flush()
    for name, starts_at in (("Passada", OLD), ("Futura", NOW + timedelta(days=3))):
        slot = Slot(
            tenant_id=tenant.id,
            resource_id=resource.id,
            starts_at=starts_at,
            ends_at=starts_at + timedelta(hours=1),
        )
        session.add(slot)
        await session.flush()
        common = {"tenant_id": tenant.id, "channel": "web", "external_chat_id": name}
        session.add(Booking(slot_id=slot.id, customer_name=name, created_at=OLD, **common))
        session.add(
            BookingProposal(
                slot_id=slot.id,
                customer_name=name,
                action=ProposalAction.BOOK,
                proposed_in="1",
                created_at=OLD,
                **common,
            )
        )
    await session.flush()

    await retention.delete_older_than(session, LIMIT)

    assert (await session.scalars(select(Booking.customer_name))).all() == ["Futura"]
    assert await session.scalar(select(func.count(BookingProposal.id))) == 0
