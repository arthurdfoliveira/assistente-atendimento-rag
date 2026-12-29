"""Uma mensagem pode ser entregue várias vezes, mas é respondida uma só."""

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import bootstrap
from app.agent.assistant import UNAVAILABLE, Reply, Turn
from app.channels.base import IncomingMessage
from app.channels.telegram import SECRET_HEADER
from app.core.config import Settings
from app.main import create_app
from app.models import (
    Conversation,
    ConversationStatus,
    Handoff,
    HandoffReason,
    Message,
    MessageRole,
    Tenant,
)
from app.rag.search import SearchHit
from app.services.answering import Inquiry
from app.services.handoff import BOT_OFF, WELCOME_BACK
from app.services.messages import (
    HISTORY_LIMIT,
    LIMITED,
    MAX_QUESTION_CHARS,
    TOO_LONG,
    MessageProcessor,
)
from app.services.rate_limit import RateLimitedError, RateLimiter, Scope

Sessions = async_sessionmaker[AsyncSession]


CONFIG: dict[str, Any] = {
    "description": "um negócio",
    "tone": "Direto",
    "timezone": "America/Sao_Paulo",
    "human_support_hours": [{"days": ["seg"], "opens": "09:00", "closes": "18:00"}],
}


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

    def parse(self, payload: dict[str, Any]) -> list[IncomingMessage]:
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


class FakeResponder:
    """Faz o papel do agente: repete a pergunta e guarda o histórico que recebeu."""

    def __init__(self) -> None:
        self.inquiries: list[Inquiry] = []
        self.handoff: HandoffReason | None = None

    async def __call__(self, tenant: Tenant, inquiry: Inquiry) -> Reply:
        self.inquiries.append(inquiry)
        return Reply(inquiry.text, "chat", model="falso", handoff=self.handoff)

    @property
    def histories(self) -> list[list[Turn]]:
        return [list(inquiry.history) for inquiry in self.inquiries]


def make_message(external_id: str = "1", chat_id: str = "9", text: str = "oi") -> IncomingMessage:
    return IncomingMessage(
        channel="telegram", external_id=external_id, chat_id=chat_id, sender_name="Maria", text=text
    )


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


@pytest.fixture
def responder() -> FakeResponder:
    return FakeResponder()


@pytest.fixture
def processor(
    sessions: Sessions, channel: FakeChannel, responder: FakeResponder
) -> MessageProcessor:
    return MessageProcessor(
        sessions, {"telegram": channel}, tenant_slug="negocio-teste", respond=responder
    )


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
    assert (question.model, reply.model) == (None, "falso")
    assert question.processed_at is not None
    assert question.conversation_id == reply.conversation_id


async def test_fontes_ficam_no_banco_e_nao_vao_para_o_cliente(
    channel: FakeChannel, sessions: Sessions
) -> None:
    async def respond(tenant: Tenant, inquiry: Inquiry) -> Reply:
        return Reply("Custa R$ 40.", "answer", (SearchHit("Corte: R$ 40", "Preços", "p.md"),))

    processor = MessageProcessor(sessions, {"telegram": channel}, "negocio-teste", respond)
    await processor.process(make_message())

    assert channel.sent == [("9", "Custa R$ 40.")]
    question, reply = await saved_messages(sessions)
    assert question.sources is None
    assert reply.sources == [{"title": "Preços", "content": "Corte: R$ 40"}]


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


async def test_bot_desligado_avisa_uma_vez_e_nao_usa_o_llm(
    processor: MessageProcessor, channel: FakeChannel, responder: FakeResponder, sessions: Sessions
) -> None:
    async with sessions.begin() as session:
        session.add(Tenant(slug="negocio-teste", name="Negócio", bot_enabled=False))

    await processor.process(make_message("1"))
    await processor.process(make_message("2", text="alô?"))

    assert channel.sent == [("9", BOT_OFF)]
    assert responder.inquiries == []
    contents = [item.content for item in await saved_messages(sessions)]
    assert contents == ["oi", BOT_OFF, "alô?"]


async def test_bot_desligado_ainda_chama_atendente(
    processor: MessageProcessor, channel: FakeChannel, sessions: Sessions
) -> None:
    async with sessions.begin() as session:
        session.add(Tenant(slug="negocio-teste", name="Negócio", bot_enabled=False, config=CONFIG))

    await processor.process(make_message("1", text="atendente"))
    assert await open_handoffs(sessions) == [HandoffReason.REQUESTED]
    # Não há bot para onde voltar: nem a dica aparece, nem o comando tira da fila
    assert "voltar" not in channel.sent[0][1]
    await processor.process(make_message("2", text="voltar"))
    assert len(channel.sent) == 1
    assert await open_handoffs(sessions) == [HandoffReason.REQUESTED]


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
    migrated_url: str,
    redis_url: str,
    sessions: Sessions,
    channel: FakeChannel,
    responder: FakeResponder,
    telegram_texto: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_embedder(settings: Settings) -> None:
        return None

    # Sem isto, a API baixaria o modelo de embedding e montaria o LLM
    monkeypatch.setattr(bootstrap, "build_embedder", no_embedder)
    monkeypatch.setattr(bootstrap, "build_responder", lambda *_: responder)
    settings = Settings(
        app_env="test",
        queue_backend="inprocess",
        database_url=migrated_url,
        redis_url=redis_url,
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


async def test_agente_recebe_so_o_que_veio_antes_nesta_conversa(
    processor: MessageProcessor, responder: FakeResponder
) -> None:
    await processor.process(make_message("1", chat_id="outro", text="segredo de outro cliente"))
    await processor.process(make_message("2", text="primeira"))
    await processor.process(make_message("3", text="segunda"))

    assert responder.histories == [[], [], [Turn(True, "primeira"), Turn(False, "primeira")]]


async def test_historico_tem_limite_e_fica_em_ordem(
    processor: MessageProcessor, responder: FakeResponder
) -> None:
    for number in range(8):
        await processor.process(make_message(str(number), text=f"m{number}"))

    last = responder.histories[-1]
    assert len(last) == HISTORY_LIMIT
    assert [turn.text for turn in last[-2:]] == ["m6", "m6"]
    assert last[0] == Turn(True, "m2")


async def test_agente_sabe_de_quem_e_a_mensagem(
    processor: MessageProcessor, responder: FakeResponder, sessions: Sessions
) -> None:
    await processor.process(make_message("77", chat_id="9"))

    (inquiry,) = responder.inquiries
    (question, _) = await saved_messages(sessions)
    assert (inquiry.channel, inquiry.chat_id, inquiry.message_key) == (
        "telegram",
        "9",
        "telegram:77",
    )
    assert inquiry.conversation_id == question.conversation_id


# --- atendente ---


async def open_handoffs(sessions: Sessions) -> list[HandoffReason]:
    async with sessions() as session:
        query = select(Handoff.reason).where(Handoff.resolved_at.is_(None))
        return list((await session.scalars(query)).all())


async def test_repasse_cala_o_bot_ate_o_cliente_voltar(
    processor: MessageProcessor, channel: FakeChannel, responder: FakeResponder, sessions: Sessions
) -> None:
    responder.handoff = HandoffReason.UPSET
    await processor.process(make_message("1", text="que absurdo"))
    assert await open_handoffs(sessions) == [HandoffReason.UPSET]

    responder.handoff = None
    await processor.process(make_message("2", text="tem alguém aí?"))
    assert len(channel.sent) == 1

    await processor.process(make_message("3", text="Voltar"))
    assert channel.sent[-1] == ("9", WELCOME_BACK)
    assert await open_handoffs(sessions) == []

    await processor.process(make_message("4", text="abre hoje?"))
    assert channel.sent[-1] == ("9", "abre hoje?")


async def test_pedir_atendente_funciona_sem_llm(
    processor: MessageProcessor, channel: FakeChannel, responder: FakeResponder, sessions: Sessions
) -> None:
    async with sessions.begin() as session:
        session.add(Tenant(slug="negocio-teste", name="Negócio", config=CONFIG))

    await processor.process(make_message(text="Atendente"))

    assert responder.inquiries == []
    # O começo depende do dia e da hora; a dica de volta aparece sempre
    assert 'escreva "voltar"' in channel.sent[0][1]
    assert await open_handoffs(sessions) == [HandoffReason.REQUESTED]


async def test_repasse_reprocessado_nao_cria_outro_pedido(
    processor: MessageProcessor, channel: FakeChannel, responder: FakeResponder, sessions: Sessions
) -> None:
    responder.handoff = HandoffReason.REQUESTED
    channel.fail_next = True
    with pytest.raises(RuntimeError):
        await processor.process(make_message())
    # O cliente não foi avisado, então nada pode ter mudado
    assert await open_handoffs(sessions) == []

    await processor.process(make_message())
    await processor.process(make_message())

    assert await open_handoffs(sessions) == [HandoffReason.REQUESTED]


async def test_mensagem_enorme_nao_chega_ao_llm(
    processor: MessageProcessor, channel: FakeChannel, responder: FakeResponder
) -> None:
    await processor.process(make_message("1", text="a" * (MAX_QUESTION_CHARS + 1)))
    await processor.process(make_message("2", text="oi"))

    assert channel.sent[0] == ("9", TOO_LONG)
    (inquiry,) = responder.inquiries
    assert all(len(turn.text) <= MAX_QUESTION_CHARS for turn in inquiry.history)


class FakeLimiter(RateLimiter):
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.spent: list[tuple[str, str]] = []

    async def spend(self, message_key: str, visitor: str, network: str | None = None) -> None:
        self.spent.append((message_key, visitor))
        if self.error:
            raise self.error


async def test_limite_avisa_uma_vez_e_depois_se_cala(
    sessions: Sessions, channel: FakeChannel, responder: FakeResponder
) -> None:
    limiter = FakeLimiter()
    processor = MessageProcessor(
        sessions, {"telegram": channel}, "negocio-teste", responder, limiter
    )
    await processor.process(make_message("1", text="oi"))
    limiter.error = RateLimitedError(Scope.BURST, 30)
    for number in ("2", "3"):
        await processor.process(make_message(number, text="spam"))
    limiter.error = None
    await processor.process(make_message("4", text="voltei"))

    assert [text for _, text in channel.sent] == ["oi", LIMITED[Scope.BURST], "voltei"]
    assert len(responder.histories) == 2
    assert limiter.spent[0] == ("telegram:1", "telegram:9")
    # As caladas também ficam processadas: o worker não tenta de novo
    assert all(
        item.processed_at for item in await saved_messages(sessions) if item.role == "customer"
    )


async def test_sem_contador_a_ia_nao_e_chamada(
    sessions: Sessions, channel: FakeChannel, responder: FakeResponder
) -> None:
    limiter = FakeLimiter()
    limiter.error = RedisConnectionError()
    processor = MessageProcessor(
        sessions, {"telegram": channel}, "negocio-teste", responder, limiter
    )
    await processor.process(make_message())

    assert channel.sent == [("9", UNAVAILABLE)]
    assert responder.histories == []
