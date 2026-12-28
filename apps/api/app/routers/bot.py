import logging

from fastapi import APIRouter

from app.models import Tenant
from app.routers.deps import SessionsDep, UserDep
from app.schemas.panel import BotState

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/bot", tags=["painel: bot"])


@router.get("")
async def get_bot(user: UserDep, sessions: SessionsDep) -> BotState:
    async with sessions() as session:
        tenant = await session.get_one(Tenant, user.tenant_id)
    return BotState(enabled=tenant.bot_enabled)


@router.put("")
async def set_bot(state: BotState, user: UserDep, sessions: SessionsDep) -> BotState:
    """Liga ou desliga o bot. Vale a partir da próxima mensagem."""
    async with sessions.begin() as session:
        tenant = await session.get_one(Tenant, user.tenant_id)
        tenant.bot_enabled = state.enabled
    logger.info("bot %s pelo painel", "ligado" if state.enabled else "desligado")
    return state
