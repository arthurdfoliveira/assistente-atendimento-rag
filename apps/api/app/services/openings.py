"""Os próximos horários livres, para o visitante escolher com um clique."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.moments import format_moment
from app.models import Tenant
from app.repositories import agenda
from app.schemas.business import BusinessConfig
from app.schemas.chat import OpenSlot

DAYS = 7
LIMIT = 5


async def next_openings(session: AsyncSession, tenant: Tenant, now: datetime) -> list[OpenSlot]:
    """O próximo de cada recurso, para a lista não ser só de um."""
    if not tenant.config:
        return []
    business = BusinessConfig.from_tenant(tenant.name, tenant.config)
    resources = await agenda.list_resources(session, tenant.id)
    rows = await agenda.find_open_slots(
        session, tenant.id, [item.id for item in resources], now, now + timedelta(days=DAYS)
    )
    chosen: dict[uuid.UUID, OpenSlot] = {}
    for slot, resource, vacancies in rows:
        kind = business.resource_type(resource.type)
        too_late = slot.starts_at < now + timedelta(hours=kind.booking_notice_hours)
        if too_late or resource.id in chosen:
            continue
        when = format_moment(slot.starts_at.astimezone(business.zone))
        chosen[resource.id] = OpenSlot(
            resource=resource.name,
            label=kind.booking_label,
            when=when,
            vacancies=vacancies,
            message=f"Quero agendar {kind.booking_label}: {resource.name}, {when}",
        )
        if len(chosen) == LIMIT:
            break
    return list(chosen.values())
