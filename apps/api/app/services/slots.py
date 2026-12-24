"""Transforma a grade semanal do negócio em horários concretos no banco."""

import asyncio
import logging
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Resource, Tenant
from app.repositories import agenda, tenants
from app.schemas.business import BusinessConfig, Weekday, WeeklySchedule

logger = logging.getLogger(__name__)

# Até quando dá para agendar
HORIZON_DAYS = 14
REFRESH_SECONDS = 6 * 60 * 60

WEEKDAYS = list(Weekday)  # mesma ordem de date.weekday()


async def refresh(session: AsyncSession, tenant: Tenant, now: datetime | None = None) -> None:
    """Deixa os próximos dias iguais à grade. Pode rodar quantas vezes for preciso."""
    if not tenant.config:
        return
    business = BusinessConfig.from_tenant(tenant.name, tenant.config)
    now = (now or datetime.now(UTC)).astimezone(business.zone)
    slots = [
        (resource.id, start, end)
        for resource in await agenda.list_resources(session, tenant.id)
        for start, end in _occurrences(resource, business, now)
    ]
    await agenda.add_slots(session, tenant.id, slots)
    await agenda.delete_unbooked_slots(
        session, tenant.id, after=now, keep=[(resource, start) for resource, start, _ in slots]
    )


def _occurrences(
    resource: Resource, business: BusinessConfig, now: datetime
) -> Iterator[tuple[datetime, datetime]]:
    schedule = [WeeklySchedule.model_validate(item) for item in resource.details["schedule"]]
    duration = timedelta(minutes=resource.details["duration_minutes"])
    for offset in range(HORIZON_DAYS + 1):
        day = now.date() + timedelta(days=offset)
        if day in business.closed_dates:
            continue
        for start_time in _times_on(schedule, day):
            # O horário é do fuso do negócio; o Postgres guarda em UTC
            start = datetime.combine(day, start_time, tzinfo=business.zone)
            if start > now:
                yield start, start + duration


def _times_on(schedule: Sequence[WeeklySchedule], day: date) -> set[time]:
    weekday = WEEKDAYS[day.weekday()]
    return {start for week in schedule if weekday in week.days for start in week.starts_at}


async def keep_fresh(sessions: async_sessionmaker[AsyncSession], tenant_slug: str) -> None:
    """Roda para sempre: a cada dia que passa, abre mais um dia na agenda."""
    while True:
        try:
            async with sessions.begin() as session:
                await refresh(session, await tenants.get_or_create(session, tenant_slug))
        except Exception:
            # Uma falha não pode parar o processo: tenta de novo na próxima volta
            logger.exception("falha ao atualizar os horários da agenda")
        await asyncio.sleep(REFRESH_SECONDS)
