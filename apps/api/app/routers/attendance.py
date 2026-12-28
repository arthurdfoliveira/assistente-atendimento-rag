from fastapi import APIRouter

from app.repositories import handoffs
from app.routers.deps import SessionsDep, UserDep
from app.schemas.panel import QueueItem

router = APIRouter(prefix="/api/attendance", tags=["painel: atendimento"])


@router.get("")
async def list_attendance(user: UserDep, sessions: SessionsDep) -> list[QueueItem]:
    """As conversas com atendente. Primeiro quem espera resposta, e há mais tempo."""
    async with sessions() as session:
        rows = await handoffs.queue(session, user.tenant_id)
    return [
        QueueItem(
            conversation_id=row.conversation.id,
            channel=row.conversation.channel,
            customer_name=row.conversation.customer_name,
            reason=row.reason,
            waiting_since=row.waiting_since,
            last_message=row.last_message,
        )
        for row in rows
    ]
