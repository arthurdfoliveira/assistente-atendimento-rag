"""Cada regra do banco recusa o dado inválido, pelo nome da restrição.

Conferir o nome garante que a recusa veio da regra testada, e não de outra.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    EMBEDDING_DIM,
    Base,
    Booking,
    BookingStatus,
    Chunk,
    Conversation,
    ConversationStatus,
    Document,
    Message,
    MessageRole,
    Resource,
    Slot,
    Tenant,
)

START = datetime(2027, 1, 4, 10, tzinfo=UTC)
HOUR = timedelta(hours=1)


async def save[T: Base](session: AsyncSession, item: T) -> T:
    session.add(item)
    await session.flush()
    return item


async def assert_rejected(session: AsyncSession, item: Base, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        # O savepoint isola a falha: sem ele, o erro inutilizaria a transação
        async with session.begin_nested():
            session.add(item)


def make_document(tenant: Tenant, content_hash: str = "a" * 64) -> Document:
    return Document(tenant_id=tenant.id, title="FAQ", filename="faq.md", content_hash=content_hash)


def make_conversation(tenant: Tenant, chat: str = "1") -> Conversation:
    return Conversation(tenant_id=tenant.id, channel="telegram", external_chat_id=chat)


def make_message(conversation: Conversation, external_id: str | None) -> Message:
    return Message(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        channel=conversation.channel,
        external_id=external_id,
        role=MessageRole.CUSTOMER,
        content="oi",
    )


def make_resource(tenant: Tenant, capacity: int = 1) -> Resource:
    return Resource(tenant_id=tenant.id, type="sala", name="Sala 1", capacity=capacity)


def make_slot(resource: Resource, starts_at: datetime = START, duration: timedelta = HOUR) -> Slot:
    return Slot(
        tenant_id=resource.tenant_id,
        resource_id=resource.id,
        starts_at=starts_at,
        ends_at=starts_at + duration,
    )


def make_booking(slot: Slot, chat: str = "1") -> Booking:
    return Booking(
        tenant_id=slot.tenant_id,
        slot_id=slot.id,
        channel="telegram",
        external_chat_id=chat,
        customer_name="Maria",
    )


@pytest.fixture
async def slot(session: AsyncSession, tenant: Tenant) -> Slot:
    resource = await save(session, make_resource(tenant))
    return await save(session, make_slot(resource))


# --- tenants ---


async def test_slug_e_unico_e_bot_nasce_ligado(session: AsyncSession, tenant: Tenant) -> None:
    await session.refresh(tenant)
    assert tenant.bot_enabled is True

    await assert_rejected(session, Tenant(slug=tenant.slug, name="Outro"), "uq_tenants_slug")


# --- documentos ---


async def test_mesmo_arquivo_nao_entra_duas_vezes(session: AsyncSession, tenant: Tenant) -> None:
    await save(session, make_document(tenant))

    await assert_rejected(session, make_document(tenant), "uq_documents_tenant_id_content_hash")


async def test_apagar_documento_apaga_trechos(session: AsyncSession, tenant: Tenant) -> None:
    document = await save(session, make_document(tenant))
    chunk = Chunk(
        tenant_id=tenant.id,
        document_id=document.id,
        position=0,
        content="texto",
        embedding=[0.1] * EMBEDDING_DIM,
    )
    await save(session, chunk)

    await session.delete(document)
    await session.flush()

    assert await session.scalar(select(func.count()).select_from(Chunk)) == 0


async def test_embedding_com_dimensao_errada_e_recusado(
    session: AsyncSession, tenant: Tenant
) -> None:
    document = await save(session, make_document(tenant))

    # SQL direto: o tipo Vector do Python já barraria antes de chegar ao banco
    with pytest.raises(DBAPIError, match="expected 384 dimensions"):
        async with session.begin_nested():
            await session.execute(
                text(
                    "INSERT INTO chunks (id, tenant_id, document_id, position, content, embedding)"
                    " VALUES (gen_random_uuid(), :tenant, :document, 0, 'x', '[1,2,3]')"
                ),
                {"tenant": tenant.id, "document": document.id},
            )


# --- conversas e mensagens ---


async def test_so_uma_conversa_aberta_por_chat(session: AsyncSession, tenant: Tenant) -> None:
    first = await save(session, make_conversation(tenant))
    await assert_rejected(session, make_conversation(tenant), "uq_conversations_open_chat")

    # Com um humano atendendo, a conversa continua aberta
    first.status = ConversationStatus.HUMAN
    await session.flush()
    await assert_rejected(session, make_conversation(tenant), "uq_conversations_open_chat")

    first.status = ConversationStatus.CLOSED
    await session.flush()
    await save(session, make_conversation(tenant))


async def test_mensagem_reenviada_pelo_canal_e_recusada(
    session: AsyncSession, tenant: Tenant
) -> None:
    conversation = await save(session, make_conversation(tenant))
    await save(session, make_message(conversation, "712345678"))

    await assert_rejected(
        session,
        make_message(conversation, "712345678"),
        "uq_messages_tenant_id_channel_external_id",
    )


async def test_mensagens_sem_id_externo_nao_colidem(session: AsyncSession, tenant: Tenant) -> None:
    conversation = await save(session, make_conversation(tenant))

    await save(session, make_message(conversation, None))
    await save(session, make_message(conversation, None))


async def test_status_desconhecido_e_recusado(session: AsyncSession, tenant: Tenant) -> None:
    conversation = await save(session, make_conversation(tenant))

    with pytest.raises(IntegrityError, match="ck_conversations_status"):
        async with session.begin_nested():
            await session.execute(
                text("UPDATE conversations SET status = 'inventado' WHERE id = :id"),
                {"id": conversation.id},
            )


# --- agenda ---


async def test_capacidade_precisa_ser_positiva(session: AsyncSession, tenant: Tenant) -> None:
    await assert_rejected(
        session, make_resource(tenant, capacity=0), "ck_resources_capacity_positive"
    )


async def test_horario_termina_depois_de_comecar(session: AsyncSession, tenant: Tenant) -> None:
    resource = await save(session, make_resource(tenant))

    await assert_rejected(
        session, make_slot(resource, duration=timedelta(0)), "ck_slots_ends_after_start"
    )


async def test_horario_repetido_e_recusado(session: AsyncSession, tenant: Tenant) -> None:
    resource = await save(session, make_resource(tenant))
    await save(session, make_slot(resource))

    await assert_rejected(session, make_slot(resource), "uq_slots_resource_id_starts_at")


async def test_cliente_nao_reserva_o_mesmo_horario_duas_vezes(
    session: AsyncSession, slot: Slot
) -> None:
    booking = await save(session, make_booking(slot, chat="1"))
    await save(session, make_booking(slot, chat="2"))
    await assert_rejected(session, make_booking(slot, chat="1"), "uq_bookings_active_customer")

    # Quem cancelou pode reservar de novo
    booking.status = BookingStatus.CANCELLED
    await session.flush()
    await save(session, make_booking(slot, chat="1"))


async def test_apagar_conversa_mantem_a_reserva(
    session: AsyncSession, tenant: Tenant, slot: Slot
) -> None:
    conversation = await save(session, make_conversation(tenant))
    booking = make_booking(slot)
    booking.conversation_id = conversation.id
    await save(session, booking)

    await session.delete(conversation)
    await session.flush()
    await session.refresh(booking)

    assert booking.conversation_id is None
