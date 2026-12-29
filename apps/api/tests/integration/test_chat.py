"""O chat do site, da pergunta à resposta, com Postgres real."""

import uuid
from collections.abc import Iterator, Mapping
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.assistant import Reply
from app.channels.base import IncomingMessage
from app.channels.web import WebChannel
from app.core.config import Settings
from app.main import create_app
from app.models import Conversation, ConversationStatus, Message, Tenant
from app.queue.base import QueueUnavailableError
from app.routers.chat import MAX_WAIT, VISITOR_COOKIE
from app.routers.deps import get_queue
from app.services.answering import Inquiry
from app.services.attendance import Attendance
from app.services.messages import MAX_QUESTION_CHARS, MessageProcessor

Sessions = async_sessionmaker[AsyncSession]
SLUG = "negocio-teste"


class FakeQueue:
    def __init__(self) -> None:
        self.messages: list[IncomingMessage] = []
        self.available = True

    async def enqueue(self, message: IncomingMessage) -> None:
        if not self.available:
            raise QueueUnavailableError
        self.messages.append(message)

    async def enqueue_document(self, document_id: uuid.UUID) -> None:
        raise NotImplementedError


@pytest.fixture
async def tenant(sessions: Sessions) -> Tenant:
    async with sessions.begin() as session:
        tenant = Tenant(slug=SLUG, name="Negócio Teste")
        session.add(tenant)
    return tenant


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def settings(migrated_url: str, redis_url: str) -> Settings:
    Redis.from_url(redis_url).flushdb()
    return Settings(
        app_env="test", database_url=migrated_url, redis_url=redis_url, tenant_slug=SLUG
    )


@pytest.fixture
def client(settings: Settings, queue: FakeQueue, tenant: Tenant) -> Iterator[TestClient]:
    app = create_app(settings)
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def processor(sessions: Sessions) -> MessageProcessor:
    async def echo(tenant: Tenant, inquiry: Inquiry) -> Reply:
        return Reply(f"eco: {inquiry.text}", "chat", model="falso")

    return MessageProcessor(sessions, {"web": WebChannel()}, SLUG, echo)


def ask(client: TestClient, text: str, key: str | None = None) -> Any:
    return client.post("/api/chat/messages", json={"id": key or str(uuid.uuid4()), "text": text})


def texts(state: Mapping[str, Any]) -> list[tuple[str, str]]:
    return [(item["role"], item["text"]) for item in state["messages"]]


async def test_pergunta_e_resposta(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor
) -> None:
    empty = client.get("/api/chat").json()
    assert empty == {
        "business": "Negócio Teste",
        "waiting": False,
        "with_human": False,
        "messages": [],
    }

    key = str(uuid.uuid4())
    response = ask(client, "  oi  ", key)
    assert response.status_code == 202
    await processor.process(queue.messages[0])

    state = client.get("/api/chat").json()
    assert texts(state) == [("customer", "oi"), ("bot", "eco: oi")]
    # É pelo id que a página troca a mensagem provisória pela gravada
    assert state["messages"][0]["id"] == key
    assert state["waiting"] is False
    assert "model" not in state["messages"][1]


async def test_cookie_e_secreto_e_o_banco_nao_o_guarda(
    client: TestClient, queue: FakeQueue
) -> None:
    header = ask(client, "oi").headers["set-cookie"].lower()

    assert "httponly" in header
    assert "samesite=lax" in header
    assert client.cookies[VISITOR_COOKIE] not in queue.messages[0].model_dump_json()
    ask(client, "de novo")
    assert queue.messages[0].chat_id == queue.messages[1].chat_id


async def test_um_visitante_nao_le_a_conversa_do_outro(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor
) -> None:
    ask(client, "meu segredo")
    await processor.process(queue.messages[0])
    chat_id = queue.messages[0].chat_id

    # Nem sem cookie, nem com um inventado, nem com o que está gravado no banco
    for cookie in (None, "inventado", chat_id):
        client.cookies.clear()
        if cookie:
            client.cookies.set(VISITOR_COOKIE, cookie)
        assert client.get("/api/chat").json()["messages"] == []


async def test_repetir_o_envio_pergunta_uma_vez_so(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor, sessions: Sessions
) -> None:
    key = str(uuid.uuid4())
    for _ in range(2):
        ask(client, "oi", key)
    client.cookies.clear()
    ask(client, "outra pessoa, mesmo id", key)

    for message in queue.messages:
        await processor.process(message)

    async with sessions() as session:
        # Duas mensagens e duas respostas: o id repetido por outra pessoa não atrapalha
        assert await session.scalar(select(func.count(Message.id))) == 4


async def test_mostra_que_espera_mas_nao_para_sempre(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor, sessions: Sessions
) -> None:
    ask(client, "oi")
    await processor._save(queue.messages[0])
    assert client.get("/api/chat").json()["waiting"] is True

    async with sessions.begin() as session:
        await session.execute(
            update(Message).values(created_at=Message.created_at - MAX_WAIT - timedelta(seconds=1))
        )
    assert client.get("/api/chat").json()["waiting"] is False


async def test_resposta_do_atendente_aparece_no_chat(
    client: TestClient,
    queue: FakeQueue,
    processor: MessageProcessor,
    sessions: Sessions,
    tenant: Tenant,
) -> None:
    ask(client, "oi")
    await processor.process(queue.messages[0])
    async with sessions() as session:
        conversation_id = (await session.scalars(select(Conversation.id))).one()

    attendance = Attendance(sessions, {"web": WebChannel()})
    await attendance.reply(tenant.id, conversation_id, uuid.uuid4(), "Sou a Ana.")

    state = client.get("/api/chat").json()
    assert texts(state)[-1] == ("human", "Sou a Ana.")
    assert state["with_human"] is True


async def test_conversa_encerrada_some_do_chat(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor, sessions: Sessions
) -> None:
    ask(client, "oi")
    await processor.process(queue.messages[0])
    async with sessions.begin() as session:
        await session.execute(update(Conversation).values(status=ConversationStatus.CLOSED))

    assert client.get("/api/chat").json()["messages"] == []


@pytest.mark.parametrize("text", ["", "  ", "a" * (MAX_QUESTION_CHARS + 1)])
async def test_texto_vazio_ou_enorme_e_recusado(
    client: TestClient, queue: FakeQueue, text: str
) -> None:
    assert ask(client, text).status_code == 422
    assert queue.messages == []


async def test_fila_fora_do_ar_avisa(client: TestClient, queue: FakeQueue) -> None:
    queue.available = False

    response = ask(client, "oi")

    assert response.status_code == 503
    assert "fora do ar" in response.json()["detail"]


async def test_passar_do_limite_avisa_quando_voltar(
    client: TestClient, queue: FakeQueue, settings: Settings
) -> None:
    settings.limit_visitor_minute = 2
    assert [ask(client, "oi").status_code for _ in range(3)] == [202, 202, 429]
    response = ask(client, "oi")

    assert 0 < int(response.headers["retry-after"]) <= 60
    assert response.json()["detail"].startswith("Muitas mensagens em pouco tempo. Tente de novo em")
    assert len(queue.messages) == 2


async def test_trocar_de_cookie_nao_escapa_do_limite(
    client: TestClient, queue: FakeQueue, settings: Settings
) -> None:
    settings.limit_ip_minute = 2
    codes = []
    for number in range(3):
        client.cookies.clear()
        # Inventar um IP no cabeçalho também não adianta
        client.headers["x-forwarded-for"] = f"203.0.113.{number}"
        codes.append(ask(client, "oi").status_code)

    assert codes == [202, 202, 429]


async def test_sem_redis_o_chat_fecha(settings: Settings, queue: FakeQueue, tenant: Tenant) -> None:
    settings.redis_url = "redis://127.0.0.1:1/0"
    app = create_app(settings)
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as client:
        assert ask(client, "oi").status_code == 503

    assert queue.messages == []


async def test_recomecar_abre_outra_conversa_com_o_mesmo_visitante(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor, sessions: Sessions
) -> None:
    ask(client, "oi")
    await processor.process(queue.messages[0])

    assert client.post("/api/chat/restart").status_code == 204

    assert client.get("/api/chat").json()["messages"] == []
    ask(client, "de novo")
    await processor.process(queue.messages[1])
    assert texts(client.get("/api/chat").json()) == [
        ("customer", "de novo"),
        ("bot", "eco: de novo"),
    ]
    # Mesmo visitante: recomeçar não zera o limite de mensagens
    assert queue.messages[0].chat_id == queue.messages[1].chat_id
    async with sessions() as session:
        assert await session.scalar(select(func.count(Conversation.id))) == 2


async def test_recomecar_sem_conversa_nao_da_erro(client: TestClient) -> None:
    assert client.post("/api/chat/restart").status_code == 204


async def test_marca_padrao_e_da_configuracao(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    assert client.get("/api/brand").json()["name"] == "Negócio Teste"
    config = {
        "description": "um negócio",
        "tone": "Direto",
        "timezone": "America/Sao_Paulo",
        "human_support_hours": [{"days": ["seg"], "opens": "09:00", "closes": "18:00"}],
        "brand": {
            "color": "#ff5224",
            "greeting": "Oi!",
            "suggestions": ["Preço?"],
            "logo": "<svg/>",
        },
    }
    async with sessions.begin() as session:
        await session.execute(update(Tenant).values(config=config))

    assert client.get("/api/brand").json() == {
        "name": "Negócio Teste",
        "color": "#ff5224",
        "greeting": "Oi!",
        "suggestions": ["Preço?"],
        "logo": "<svg/>",
    }


async def test_visitante_nao_recebe_as_fontes(
    client: TestClient, queue: FakeQueue, processor: MessageProcessor, sessions: Sessions
) -> None:
    ask(client, "oi")
    await processor.process(queue.messages[0])
    async with sessions.begin() as session:
        await session.execute(update(Message).values(sources=[{"title": "T", "content": "C"}]))

    assert "sources" not in client.get("/api/chat").text
