from datetime import UTC, datetime

from fastapi import APIRouter

from app.core.moments import start_of_day
from app.models import Tenant
from app.repositories import conversations, handoffs
from app.routers.deps import SessionsDep, UserDep
from app.schemas.business import BusinessConfig
from app.schemas.panel import ChannelCount, Overview

router = APIRouter(prefix="/api/overview", tags=["painel: início"])


@router.get("")
async def read_overview(user: UserDep, sessions: SessionsDep) -> Overview:
    async with sessions() as session:
        tenant = await session.get_one(Tenant, user.tenant_id)
        now = datetime.now(UTC)
        if tenant.config:
            now = now.astimezone(BusinessConfig.from_tenant(tenant.name, tenant.config).zone)
        since = start_of_day(now)
        channels = await conversations.count_active(session, user.tenant_id, since)
        handed_off = await handoffs.count_handed_off(session, user.tenant_id, since)
    return Overview(
        conversations=sum(channels.values()),
        handed_off=handed_off,
        channels=[
            ChannelCount(channel=channel, conversations=count)
            for channel, count in sorted(channels.items(), key=lambda item: -item[1])
        ],
    )
