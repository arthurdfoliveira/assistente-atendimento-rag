from datetime import UTC, datetime, time

from fastapi import APIRouter

from app.models import Tenant
from app.repositories import agenda
from app.routers.deps import SessionsDep, UserDep
from app.schemas.business import BusinessConfig
from app.schemas.panel import BookingItem, BookingList

router = APIRouter(prefix="/api/bookings", tags=["painel: agendamentos"])


@router.get("")
async def list_bookings(user: UserDep, sessions: SessionsDep) -> BookingList:
    """As reservas confirmadas de hoje em diante, no fuso do negócio."""
    async with sessions() as session:
        tenant = await session.get_one(Tenant, user.tenant_id)
        if not tenant.config:
            return BookingList(timezone="UTC", items=[])  # sem configuração não há agenda
        business = BusinessConfig.from_tenant(tenant.name, tenant.config)
        today = datetime.now(UTC).astimezone(business.zone).date()
        # Desde a meia-noite: quem reservou para hoje cedo ainda interessa
        start = datetime.combine(today, time.min, tzinfo=business.zone)
        rows = await agenda.bookings_from(session, user.tenant_id, start)
    labels = {item.key: item.booking_label for item in business.resource_types}
    return BookingList(
        timezone=business.timezone,
        items=[
            BookingItem(
                id=booking.id,
                starts_at=slot.starts_at,
                resource=resource.name,
                label=labels.get(resource.type, resource.type),
                customer_name=booking.customer_name,
                channel=booking.channel,
                conversation_id=booking.conversation_id,
            )
            for booking, slot, resource in rows
        ],
    )
