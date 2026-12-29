import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, or_, select, text, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    ConversationStatus,
    Handoff,
    HandoffReason,
    Message,
    MessageRole,
)


async def start(session: AsyncSession, conversation: Conversation, reason: HandoffReason) -> None:
    """Passa a conversa para um humano. Repetir não cria outro pedido."""
    conversation.status = ConversationStatus.HUMAN
    await session.execute(
        insert(Handoff)
        .values(tenant_id=conversation.tenant_id, conversation_id=conversation.id, reason=reason)
        .on_conflict_do_nothing(
            index_elements=["conversation_id"], index_where=text("resolved_at IS NULL")
        )
    )


async def finish(session: AsyncSession, conversation: Conversation) -> None:
    """Devolve a conversa ao bot."""
    conversation.status = ConversationStatus.BOT
    await _resolve(session, conversation.id)


async def close(session: AsyncSession, conversation: Conversation) -> None:
    """Encerra de vez: a próxima mensagem do cliente abre outra conversa."""
    conversation.status = ConversationStatus.CLOSED
    await _resolve(session, conversation.id)


async def _resolve(session: AsyncSession, conversation_id: uuid.UUID) -> None:
    await session.execute(
        update(Handoff)
        .where(Handoff.conversation_id == conversation_id, Handoff.resolved_at.is_(None))
        .values(resolved_at=func.now())
    )


# --- painel ---


async def count_handed_off(session: AsyncSession, tenant_id: uuid.UUID, since: datetime) -> int:
    query = select(func.count(Handoff.conversation_id.distinct())).where(
        Handoff.tenant_id == tenant_id, Handoff.created_at >= since
    )
    return (await session.scalars(query)).one()


QUEUE_LIMIT = 200


@dataclass(frozen=True)
class QueueRow:
    conversation: Conversation
    # Vazio quando o atendente entrou sem o cliente pedir
    reason: HandoffReason | None
    # Desde quando o cliente espera. Vazio: a última palavra foi do atendente
    waiting_since: datetime | None
    # Do cliente: o aviso do bot de que chamou alguém não diz nada a quem atende
    last_message: str


async def queue(session: AsyncSession, tenant_id: uuid.UUID) -> Sequence[QueueRow]:
    """As conversas com atendente: quem espera primeiro, e há mais tempo no topo."""
    of_conversation = Message.conversation_id == Conversation.id
    answered = (
        select(func.max(Message.created_at).label("at"))
        .where(of_conversation, Message.role == MessageRole.HUMAN)
        .lateral("answered")
    )
    # A primeira mensagem do cliente que ficou sem resposta, e não a última: quem escreve
    # três vezes não pode ir para o fim da fila
    asked = (
        select(func.min(Message.created_at).label("at"))
        .where(
            of_conversation,
            Message.role == MessageRole.CUSTOMER,
            Message.created_at > answered.c.at,
        )
        .lateral("asked")
    )
    last = (
        select(Message.content)
        .where(of_conversation, Message.role == MessageRole.CUSTOMER)
        .order_by(Message.created_at.desc())
        .limit(1)
        .lateral("last")
    )
    # Uma resposta de um atendimento anterior não conta para o pedido novo
    not_answered = or_(answered.c.at.is_(None), Handoff.created_at > answered.c.at)
    waiting_since = case((not_answered, Handoff.created_at), else_=asked.c.at)
    query = (
        select(Conversation, Handoff.reason, waiting_since, last.c.content)
        .outerjoin(
            Handoff,
            and_(Handoff.conversation_id == Conversation.id, Handoff.resolved_at.is_(None)),
        )
        .join(answered, true())
        .join(asked, true())
        .join(last, true())
        .where(Conversation.tenant_id == tenant_id, Conversation.status == ConversationStatus.HUMAN)
        .order_by(waiting_since.asc().nulls_last(), Conversation.id)
        .limit(QUEUE_LIMIT)
    )
    return [QueueRow(*row) for row in (await session.execute(query)).all()]
