import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Select, func, or_, select, text, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.channels.base import IncomingMessage
from app.models import Conversation, ConversationStatus, Message, MessageRole


async def get_or_create_open(
    session: AsyncSession, tenant_id: uuid.UUID, incoming: IncomingMessage
) -> Conversation:
    """A conversa aberta deste chat, criada se não existir."""
    await session.execute(
        insert(Conversation)
        .values(
            tenant_id=tenant_id,
            channel=incoming.channel,
            external_chat_id=incoming.chat_id,
            customer_name=incoming.sender_name,
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "channel", "external_chat_id"],
            # Precisa repetir a condição do índice parcial uq_conversations_open_chat
            index_where=text("status <> 'closed'"),
        )
    )
    query = _open_chat(tenant_id, incoming.channel, incoming.chat_id)
    return (await session.scalars(query)).one()


async def find_open(
    session: AsyncSession, tenant_id: uuid.UUID, channel: str, chat_id: str
) -> Conversation | None:
    return (await session.scalars(_open_chat(tenant_id, channel, chat_id))).one_or_none()


def _open_chat(tenant_id: uuid.UUID, channel: str, chat_id: str) -> Select[Conversation]:
    return select(Conversation).where(
        Conversation.tenant_id == tenant_id,
        Conversation.channel == channel,
        Conversation.external_chat_id == chat_id,
        Conversation.status != ConversationStatus.CLOSED,
    )


async def lock(session: AsyncSession, conversation_id: uuid.UUID) -> Conversation:
    """Trava a conversa até o fim da transação: um processamento por vez.

    key_share=True usa a trava que ainda deixa gravar mensagens novas nesta
    conversa. Com a trava comum, elas só seriam salvas depois da resposta.
    """
    query = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update(key_share=True)
    )
    return (await session.scalars(query)).one()


class ConversationBusyError(Exception):
    """O bot está com a conversa travada, no meio de uma resposta."""


# Código do Postgres para "desisti de esperar a trava"
LOCK_NOT_AVAILABLE = "55P03"


async def lock_for_panel(
    session: AsyncSession, tenant_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation | None:
    """Trava a conversa, mas desiste logo: há uma pessoa esperando diante da tela.

    Uma resposta do LLM pode levar dezenas de segundos com a trava na mão.
    """
    await session.execute(text("SET LOCAL lock_timeout = '3s'"))
    query = (
        select(Conversation)
        .where(Conversation.tenant_id == tenant_id, Conversation.id == conversation_id)
        .with_for_update(key_share=True)
    )
    try:
        return (await session.scalars(query)).one_or_none()
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) == LOCK_NOT_AVAILABLE:
            raise ConversationBusyError from None
        raise


async def find_by_external_id(
    session: AsyncSession, conversation: Conversation, external_id: str
) -> Message | None:
    query = select(Message).where(
        Message.conversation_id == conversation.id, Message.external_id == external_id
    )
    return (await session.scalars(query)).one_or_none()


async def find_incoming(
    session: AsyncSession, tenant_id: uuid.UUID, incoming: IncomingMessage
) -> Message | None:
    query = select(Message).where(
        Message.tenant_id == tenant_id,
        Message.channel == incoming.channel,
        Message.external_id == incoming.external_id,
    )
    return (await session.scalars(query)).one_or_none()


def _next_moment(conversation_id: uuid.UUID) -> ColumnElement[datetime]:
    """A hora de gravar uma mensagem, sempre depois da última desta conversa.

    O relógio pode voltar: o sistema o acerta de tempos em tempos, e um segundo para trás
    bastava para a resposta aparecer antes da pergunta.
    """
    last = select(func.max(Message.created_at) + timedelta(microseconds=1)).where(
        Message.conversation_id == conversation_id
    )
    # Na primeira mensagem não há última, e o greatest ignora o nulo
    return func.greatest(func.clock_timestamp(), last.scalar_subquery())


async def add_incoming(
    session: AsyncSession, conversation: Conversation, incoming: IncomingMessage
) -> None:
    """Grava a mensagem do cliente. Se ela já existir, não faz nada."""
    await session.execute(
        insert(Message)
        .values(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            channel=incoming.channel,
            external_id=incoming.external_id,
            role=MessageRole.CUSTOMER,
            content=incoming.text,
            created_at=_next_moment(conversation.id),
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "channel", "external_id"])
    )


async def recent(
    session: AsyncSession, conversation_id: uuid.UUID, limit: int
) -> Sequence[Message]:
    """As últimas mensagens já tratadas, da mais antiga para a mais nova.

    Uma mensagem do cliente ainda não processada fica de fora: ela vai ser respondida
    na vez dela, e não faz parte do que veio antes desta.
    """
    query = (
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            or_(Message.role != MessageRole.CUSTOMER, Message.processed_at.is_not(None)),
        )
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    return (await session.scalars(query)).all()[::-1]


async def last_reply(session: AsyncSession, conversation_id: uuid.UUID) -> str | None:
    """O último texto que o cliente recebeu, do bot ou de um atendente."""
    query = (
        select(Message.content)
        .where(Message.conversation_id == conversation_id, Message.role != MessageRole.CUSTOMER)
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    return await session.scalar(query)


def add_reply(
    session: AsyncSession,
    conversation: Conversation,
    content: str,
    model: str | None,
    sources: list[dict[str, str]] | None = None,
) -> None:
    session.add(
        Message(
            tenant_id=conversation.tenant_id,
            conversation_id=conversation.id,
            channel=conversation.channel,
            role=MessageRole.BOT,
            content=content,
            model=model,
            sources=sources,
            created_at=_next_moment(conversation.id),
        )
    )


async def add_human_reply(
    session: AsyncSession, conversation: Conversation, content: str, external_id: str
) -> Message:
    message = Message(
        tenant_id=conversation.tenant_id,
        conversation_id=conversation.id,
        channel=conversation.channel,
        external_id=external_id,
        role=MessageRole.HUMAN,
        content=content,
        created_at=_next_moment(conversation.id),
    )
    session.add(message)
    await session.flush()
    await session.refresh(message)  # a hora vem do banco
    return message


async def mark_processed(session: AsyncSession, message: Message) -> None:
    message.processed_at = await session.scalar(select(func.clock_timestamp()))


# --- painel ---


async def count_active(
    session: AsyncSession, tenant_id: uuid.UUID, since: datetime
) -> dict[str, int]:
    """Quantas conversas tiveram mensagem de cliente, em cada canal."""
    query = (
        select(Message.channel, func.count(Message.conversation_id.distinct()))
        .where(
            Message.tenant_id == tenant_id,
            Message.role == MessageRole.CUSTOMER,
            Message.created_at >= since,
        )
        .group_by(Message.channel)
    )
    return {channel: count for channel, count in (await session.execute(query)).all()}


async def list_page(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    status: ConversationStatus | None,
    limit: int,
    offset: int,
) -> Sequence[tuple[Conversation, str, datetime]]:
    """As conversas e a última mensagem de cada uma, da mais recente para a mais antiga."""
    # LATERAL: para cada conversa, busca só a última mensagem, pelo índice
    last = (
        select(Message.content, Message.created_at)
        .where(Message.conversation_id == Conversation.id)
        .order_by(Message.created_at.desc())
        .limit(1)
        .lateral()
    )
    query = (
        select(Conversation, last.c.content, last.c.created_at)
        .join(last, true())
        .where(Conversation.tenant_id == tenant_id)
        .order_by(last.c.created_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    if status is not None:
        query = query.where(Conversation.status == status)
    return [(row[0], row[1], row[2]) for row in (await session.execute(query)).all()]


async def get(
    session: AsyncSession, tenant_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation | None:
    query = select(Conversation).where(
        Conversation.tenant_id == tenant_id, Conversation.id == conversation_id
    )
    return (await session.scalars(query)).one_or_none()


MAX_HISTORY = 500


async def history(
    session: AsyncSession, conversation_id: uuid.UUID, limit: int = MAX_HISTORY
) -> Sequence[Message]:
    """As mensagens da conversa, em ordem. Só as últimas, se for enorme."""
    query = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(limit)
    )
    return (await session.scalars(query)).all()[::-1]
