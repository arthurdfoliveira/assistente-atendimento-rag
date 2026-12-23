import uuid
from collections.abc import Collection, Sequence

from sqlalchemy import delete, exists, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Booking, Resource, Slot
from app.schemas.business import ResourceConfig


async def upsert(session: AsyncSession, tenant_id: uuid.UUID, config: ResourceConfig) -> None:
    """Cria ou atualiza pelo tipo e nome. O id não muda, e as reservas continuam."""
    changes = {
        "capacity": config.capacity,
        "details": config.model_dump(mode="json", exclude={"type", "name", "capacity"}),
    }
    await session.execute(
        insert(Resource)
        .values(tenant_id=tenant_id, type=config.type, name=config.name, **changes)
        .on_conflict_do_update(index_elements=["tenant_id", "type", "name"], set_=changes)
    )


async def delete_missing(
    session: AsyncSession, tenant_id: uuid.UUID, keep: Collection[tuple[str, str]]
) -> Sequence[str]:
    """Apaga os recursos fora de `keep`. Os que têm reserva ficam."""
    booked = exists(
        select(Booking.id)
        .join(Slot, Slot.id == Booking.slot_id)
        .where(Slot.resource_id == Resource.id)
    )
    query = (
        delete(Resource)
        .where(
            Resource.tenant_id == tenant_id,
            tuple_(Resource.type, Resource.name).not_in(keep),
            ~booked,
        )
        .returning(Resource.name)
        .execution_options(synchronize_session=False)
    )
    return (await session.scalars(query)).all()
