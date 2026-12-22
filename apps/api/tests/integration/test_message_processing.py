"""Uma mensagem pode ser entregue várias vezes, mas é respondida uma só."""

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.channels.base import IncomingMessage
from app.channels.telegram import SECRET_HEADER
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.main import create_app
from app.models import Conversation, ConversationStatus, Message, MessageRole, Tenant
from app.services.messages import MessageProcessor

Sessions = async_sessionmaker[AsyncSession]


class FakeChannel:
    name = "telegram"

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail_next = False
        self.delay = 0.0
        self.active = 0
        self.max_active = 0

    def verify(self, headers: Mapping[str, str], body: bytes) -> bool:
        raise NotImplementedError

    def parse(self, payload: dict[str, Any]) -> IncomingMessage | None:
        raise NotImplementedError

    async def send_text(self, chat_id: str, text: str) -> None:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("falha simulada")
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(self.delay)
        self.active -= 1
        self.sent.append((chat_id, text))


def make_message(external_id: str = "1", chat_id: str = "9", text: str = "oi") -> IncomingMessage:
    return IncomingMessage(
        channel="telegram", external_id=external_id, chat_id=chat_id, sender_name="Maria", text=text
    )


@pytest.fixture
async def sessions(migrated_url: str) -> AsyncIterator[Sessions]:
    # O processador abre as próprias transações, então aqui os dados são gravados
    # de verdade e apagados no fim, em vez de desfeitos.
    engine = create_engine(migrated_url)
    yield create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE tenants CASCADE"))
    await engine.dispose()


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


@pytest.fixture
def processor(sessions: Sessions, channel: FakeChannel) -> MessageProcessor:
    return MessageProcessor(sessions, {"telegram": channel}, tenant_slug="negocio-teste")


async def saved_messages(sessions: Sessions) -> Sequence[Message]:
    async with sessions() as session:
        return (await session.scalars(select(Message).order_by(Message.created_at))).all()


async def test_salva_a_conversa_e_responde(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    await processor.process(make_message(text="bom dia"))

    assert channel.sent == [("9", "bom dia")]
    question, reply = await saved_messages(sessions)
    assert (question.role, question.content) == (MessageRole.CUSTOMER, "bom dia")
    assert (reply.role, reply.content) == (MessageRole.BOT, "bom dia")
    assert question.processed_at is not None
    assert question.conversation_id == reply.conversation_id


async def test_entrega_repetida_e_respondida_uma_vez(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    await processor.process(make_message())
    await processor.process(make_message())

    assert len(channel.sent) == 1
    assert len(await saved_messages(sessions)) == 2


async def test_entregas_simultaneas_sao_respondidas_uma_vez(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    channel.delay = 0.05

    await asyncio.gather(*(processor.process(make_message()) for _ in range(5)))

    assert len(channel.sent) == 1
    assert len(await saved_messages(sessions)) == 2


async def test_falha_no_envio_nao_perde_a_mensagem(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    channel.fail_next = True
    with pytest.raises(RuntimeError):
        await processor.process(make_message())
    (question,) = await saved_messages(sessions)
    assert question.processed_at is None

    await processor.process(make_message())

    assert len(channel.sent) == 1
    assert len(await saved_messages(sessions)) == 2


async def test_mesmo_chat_e_atendido_uma_mensagem_por_vez(
    processor: MessageProcessor, channel: FakeChannel
) -> None:
    channel.delay = 0.05

    await asyncio.gather(*(processor.process(make_message(str(n))) for n in range(4)))

    assert len(channel.sent) == 4
    assert channel.max_active == 1


async def test_chats_diferentes_sao_atendidos_ao_mesmo_tempo(
    processor: MessageProcessor, channel: FakeChannel
) -> None:
    channel.delay = 0.2

    await asyncio.gather(*(processor.process(make_message(str(n), chat_id=str(n))) for n in (1, 2)))

    assert channel.max_active == 2


async def test_mensagem_nova_e_salva_enquanto_a_anterior_e_respondida(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    channel.delay = 0.5
    first = asyncio.create_task(processor.process(make_message("1")))
    while channel.active == 0:
        await asyncio.sleep(0.01)

    second = asyncio.create_task(processor.process(make_message("2")))
    async with asyncio.timeout(0.4):
        while len(await saved_messages(sessions)) < 2:
            await asyncio.sleep(0.01)
    assert channel.sent == []  # a primeira resposta ainda não saiu

    await asyncio.gather(first, second)
    assert len(channel.sent) == 2


async def test_com_humano_atendendo_o_bot_fica_calado(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    await processor.process(make_message("1"))
    async with sessions.begin() as session:
        await session.execute(update(Conversation).values(status=ConversationStatus.HUMAN))

    await processor.process(make_message("2", text="ainda está aí?"))

    assert len(channel.sent) == 1
    last = (await saved_messages(sessions))[-1]
    assert last.content == "ainda está aí?"
    assert last.processed_at is not None


async def test_bot_desligado_salva_mas_nao_responde(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    async with sessions.begin() as session:
        session.add(Tenant(slug="negocio-teste", name="Negócio", bot_enabled=False))

    await processor.process(make_message())

    assert channel.sent == []
    assert len(await saved_messages(sessions)) == 1


async def test_reenvio_nao_reabre_conversa_encerrada(
    processor: MessageProcessor, sessions: Sessions
) -> None:
    await processor.process(make_message("1"))
    async with sessions.begin() as session:
        await session.execute(update(Conversation).values(status=ConversationStatus.CLOSED))

    await processor.process(make_message("1"))
    async with sessions() as session:
        assert len((await session.scalars(select(Conversation))).all()) == 1

    # Já uma mensagem nova começa outra conversa
    await processor.process(make_message("2"))
    async with sessions() as session:
        assert len((await session.scalars(select(Conversation))).all()) == 2


async def test_webhook_ate_a_resposta_no_modo_de_producao(
    migrated_url: str, sessions: Sessions, channel: FakeChannel, telegram_texto: dict[str, Any]
) -> None:
    settings = Settings(
        app_env="test",
        queue_backend="inprocess",
        database_url=migrated_url,
        tenant_slug="negocio-teste",
        telegram_bot_token="123456:TOKEN-DE-TESTE",
        telegram_webhook_secret="segredo-de-teste",
    )
    app = create_app(settings)
    channel.delay = 0.2

    def deliver() -> None:
        with TestClient(app) as client:
            # Mantém o verify e o parse reais e troca só o envio, para não usar a rede
            app.state.channels["telegram"].send_text = channel.send_text
            headers = {SECRET_HEADER: "segredo-de-teste"}
            for _ in range(2):
                response = client.post("/webhooks/telegram", json=telegram_texto, headers=headers)
                assert response.status_code == 200
            assert channel.sent == []  # respondeu ao canal antes de processar

    # Sair do TestClient desliga a API, que espera as mensagens em andamento
    await asyncio.to_thread(deliver)

    assert channel.sent == [("987654321", "Oi, qual o horário de funcionamento?")]
    assert len(await saved_messages(sessions)) == 2
