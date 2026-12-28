import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, delete, exists, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, BookingProposal, BookingStatus, ProposalAction, Resource, Slot


@dataclass(frozen=True)
class CustomerKey:
    """Quem é o cliente. Toda consulta de reserva passa por aqui."""

    tenant_id: uuid.UUID
    channel: str
    chat_id: str


async def list_resources(session: AsyncSession, tenant_id: uuid.UUID) -> Sequence[Resource]:
    query = select(Resource).where(Resource.tenant_id == tenant_id).order_by(Resource.name)
    return (await session.scalars(query)).all()


# --- horários ---


async def add_slots(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    slots: Collection[tuple[uuid.UUID, datetime, datetime]],
) -> None:
    if not slots:
        return
    rows = [
        {"tenant_id": tenant_id, "resource_id": resource, "starts_at": start, "ends_at": end}
        for resource, start, end in slots
    ]
    await session.execute(
        insert(Slot).on_conflict_do_nothing(index_elements=["resource_id", "starts_at"]), rows
    )


async def delete_unbooked_slots(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    after: datetime,
    keep: Collection[tuple[uuid.UUID, datetime]],
) -> None:
    """Apaga os horários futuros fora de `keep`. Os que já tiveram reserva ficam."""
    await session.execute(
        delete(Slot)
        .where(
            Slot.tenant_id == tenant_id,
            Slot.starts_at > after,
            tuple_(Slot.resource_id, Slot.starts_at).not_in(keep),
            ~exists().where(Booking.slot_id == Slot.id),
        )
        .execution_options(synchronize_session=False)
    )


async def find_open_slots(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    resource_ids: Collection[uuid.UUID],
    start: datetime,
    end: datetime,
) -> Sequence[tuple[Slot, Resource, int]]:
    """Horários com vaga no período, e quantas vagas restam em cada um."""
    taken = func.count(Booking.id)
    query = (
        select(Slot, Resource, (Resource.capacity - taken).label("vacancies"))
        .join(Resource, Resource.id == Slot.resource_id)
        .outerjoin(
            Booking, and_(Booking.slot_id == Slot.id, Booking.status == BookingStatus.CONFIRMED)
        )
        .where(
            Slot.tenant_id == tenant_id,
            Slot.resource_id.in_(resource_ids),
            Slot.starts_at >= start,
            Slot.starts_at < end,
        )
        .group_by(Slot.id, Resource.id)
        .having(taken < Resource.capacity)
        .order_by(Slot.starts_at, Resource.name)
    )
    return [(slot, resource, left) for slot, resource, left in (await session.execute(query)).all()]


async def get_slot(
    session: AsyncSession, tenant_id: uuid.UUID, slot_id: uuid.UUID, *, lock: bool = False
) -> tuple[Slot, Resource] | None:
    query = (
        select(Slot, Resource)
        .join(Resource, Resource.id == Slot.resource_id)
        .where(Slot.tenant_id == tenant_id, Slot.id == slot_id)
    )
    if lock:
        # Trava só o horário: quem disputa a mesma vaga espera a vez
        query = query.with_for_update(of=Slot)
    row = (await session.execute(query)).one_or_none()
    return (row[0], row[1]) if row else None


# --- reservas ---


async def count_taken(session: AsyncSession, slot_id: uuid.UUID) -> int:
    query = select(func.count()).where(
        Booking.slot_id == slot_id, Booking.status == BookingStatus.CONFIRMED
    )
    return (await session.scalars(query)).one()


async def find_booking(
    session: AsyncSession, customer: CustomerKey, slot_id: uuid.UUID
) -> Booking | None:
    query = select(Booking).where(*_owned_by(customer), Booking.slot_id == slot_id)
    return (await session.scalars(query)).one_or_none()


async def count_bookings(session: AsyncSession, customer: CustomerKey, resource_type: str) -> int:
    """Inclui as passadas: o limite por cliente vale para sempre."""
    query = (
        select(func.count())
        .select_from(Booking)
        .join(Slot, Slot.id == Booking.slot_id)
        .join(Resource, Resource.id == Slot.resource_id)
        .where(*_owned_by(customer), Resource.type == resource_type)
    )
    return (await session.scalars(query)).one()


async def upcoming_bookings(
    session: AsyncSession, customer: CustomerKey, after: datetime
) -> Sequence[tuple[Booking, Slot, Resource]]:
    query = (
        select(Booking, Slot, Resource)
        .join(Slot, Slot.id == Booking.slot_id)
        .join(Resource, Resource.id == Slot.resource_id)
        .where(*_owned_by(customer), Slot.starts_at > after)
        .order_by(Slot.starts_at)
    )
    return [(row[0], row[1], row[2]) for row in (await session.execute(query)).all()]


MAX_LISTED = 500


async def bookings_from(
    session: AsyncSession, tenant_id: uuid.UUID, start: datetime
) -> Sequence[tuple[Booking, Slot, Resource]]:
    """As reservas confirmadas de todos os clientes, da mais próxima para a mais distante."""
    query = (
        select(Booking, Slot, Resource)
        .join(Slot, Slot.id == Booking.slot_id)
        .join(Resource, Resource.id == Slot.resource_id)
        .where(
            Booking.tenant_id == tenant_id,
            Booking.status == BookingStatus.CONFIRMED,
            Slot.starts_at >= start,
        )
        .order_by(Slot.starts_at, Resource.name, Booking.created_at)
        .limit(MAX_LISTED)
    )
    return [(row[0], row[1], row[2]) for row in (await session.execute(query)).all()]


def _owned_by(customer: CustomerKey) -> tuple[ColumnElement[bool], ...]:
    return (
        Booking.tenant_id == customer.tenant_id,
        Booking.channel == customer.channel,
        Booking.external_chat_id == customer.chat_id,
        Booking.status == BookingStatus.CONFIRMED,
    )


# --- propostas ---


async def save_proposal(
    session: AsyncSession,
    customer: CustomerKey,
    action: ProposalAction,
    slot_id: uuid.UUID,
    customer_name: str,
    message_key: str,
    now: datetime,
) -> None:
    changes = {
        "action": action,
        "slot_id": slot_id,
        "customer_name": customer_name,
        "proposed_in": message_key,
        "confirmed_in": None,
        "created_at": now,
    }
    await session.execute(
        insert(BookingProposal)
        .values(
            tenant_id=customer.tenant_id,
            channel=customer.channel,
            external_chat_id=customer.chat_id,
            **changes,
        )
        .on_conflict_do_update(
            index_elements=["tenant_id", "channel", "external_chat_id"],
            set_=changes,
        )
    )


async def get_proposal(session: AsyncSession, customer: CustomerKey) -> BookingProposal | None:
    query = select(BookingProposal).where(
        BookingProposal.tenant_id == customer.tenant_id,
        BookingProposal.channel == customer.channel,
        BookingProposal.external_chat_id == customer.chat_id,
    )
    return (await session.scalars(query)).one_or_none()
