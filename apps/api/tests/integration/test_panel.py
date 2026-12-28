"""As rotas do painel, com Postgres e Redis reais."""

import uuid
from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.main import create_app
from app.models import (
    EMBEDDING_DIM,
    Chunk,
    Conversation,
    ConversationStatus,
    Document,
    DocumentStatus,
    Message,
    MessageRole,
    Tenant,
    User,
)
from app.queue.base import QueueUnavailableError
from app.rag.ingestion import DocumentIngestor
from app.routers.conversations import PAGE_SIZE
from app.routers.deps import get_queue
from app.services.documents import MAX_UPLOAD_BYTES, DocumentProcessor
from app.services.login import MAX_ATTEMPTS

Sessions = async_sessionmaker[AsyncSession]

PASSWORD = "senha-bem-comprida"
# Calculado uma vez: o argon2 é lento de propósito
PASSWORD_HASH = hash_password(PASSWORD)


class FakeQueue:
    def __init__(self) -> None:
        self.documents: list[uuid.UUID] = []
        self.available = True

    async def enqueue(self, message: object) -> None:
        raise NotImplementedError

    async def enqueue_document(self, document_id: uuid.UUID) -> None:
        if not self.available:
            raise QueueUnavailableError
        self.documents.append(document_id)


class FakeEmbedder:
    name = "falso"
    max_tokens = 50

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] * EMBEDDING_DIM for _ in texts]


async def add_tenant(sessions: Sessions, slug: str) -> Tenant:
    async with sessions.begin() as session:
        tenant = Tenant(slug=slug, name=f"Negócio {slug}")
        session.add(tenant)
        await session.flush()
        session.add(
            User(
                tenant_id=tenant.id,
                email=f"{slug}@teste.com",
                name="Ana",
                password_hash=PASSWORD_HASH,
            )
        )
    return tenant


@pytest.fixture
async def tenant(sessions: Sessions) -> Tenant:
    return await add_tenant(sessions, "a")


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(migrated_url: str, redis_url: str, queue: FakeQueue) -> Iterator[TestClient]:
    Redis.from_url(redis_url).flushdb()
    settings = Settings(
        app_env="test",
        database_url=migrated_url,
        redis_url=redis_url,
        jwt_secret="segredo-de-teste-com-mais-de-32-bytes",
    )
    app = create_app(settings)
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, email: str = "a@teste.com", password: str = PASSWORD) -> Any:
    return client.post("/api/auth/login", json={"email": email, "password": password})


def upload(
    client: TestClient, name: str = "regras.md", content: bytes = b"# Regras\n\nTexto."
) -> Any:
    return client.post("/api/documents", files={"file": (name, content)})


# --- sessão ---


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/auth/me"),
        ("GET", "/api/documents"),
        ("POST", "/api/documents"),
        ("DELETE", f"/api/documents/{uuid.uuid4()}"),
        ("GET", "/api/conversations"),
        ("GET", f"/api/conversations/{uuid.uuid4()}"),
    ],
)
async def test_sem_login_nada_abre(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path).status_code == 401


async def test_toda_rota_do_painel_exige_login(client: TestClient) -> None:
    # Uma rota nova sem proteção faz este teste falhar, mesmo que ninguém se lembre dela
    public = {"/api/auth/login", "/api/auth/logout"}
    schema = client.get("/openapi.json").json()

    for path, methods in schema["paths"].items():
        if not path.startswith("/api/") or path in public:
            continue
        for method in methods:
            url = path.replace("{document_id}", str(uuid.uuid4()))
            url = url.replace("{conversation_id}", str(uuid.uuid4()))
            assert client.request(method.upper(), url).status_code == 401, (method, path)


async def test_login_cria_cookie_que_o_javascript_nao_le(
    client: TestClient, tenant: Tenant
) -> None:
    response = login(client, email=" A@Teste.com ")

    assert response.json() == {"name": "Ana", "email": "a@teste.com", "business": "Negócio a"}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert client.get("/api/auth/me").status_code == 200

    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


async def test_senha_errada_e_email_inexistente_dao_a_mesma_resposta(
    client: TestClient, tenant: Tenant
) -> None:
    wrong_password = login(client, password="errada")
    unknown = login(client, email="ninguem@teste.com")

    assert (wrong_password.status_code, unknown.status_code) == (401, 401)
    assert wrong_password.json() == unknown.json()


async def test_bloqueia_depois_de_muitas_tentativas(client: TestClient, tenant: Tenant) -> None:
    for _ in range(MAX_ATTEMPTS):
        assert login(client, password="errada").status_code == 401

    blocked = login(client)  # agora com a senha certa
    assert blocked.status_code == 429
    assert "15 min" in blocked.json()["detail"]
    assert int(blocked.headers["retry-after"]) > 0


async def test_acertar_a_senha_zera_a_contagem(client: TestClient, tenant: Tenant) -> None:
    for _ in range(2):
        for _ in range(MAX_ATTEMPTS - 1):
            login(client, password="errada")
        assert login(client).status_code == 200


async def test_apagar_o_usuario_derruba_a_sessao(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    login(client)
    async with sessions.begin() as session:
        await session.execute(delete(User))

    assert client.get("/api/auth/me").status_code == 401


# --- documentos ---


async def test_envio_fica_pendente_e_vai_para_a_fila(
    client: TestClient, tenant: Tenant, queue: FakeQueue
) -> None:
    login(client)

    response = upload(client)

    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    assert [str(item) for item in queue.documents] == [response.json()["id"]]
    assert [item["filename"] for item in client.get("/api/documents").json()] == ["regras.md"]


@pytest.mark.parametrize(
    ("name", "content", "status", "message"),
    [
        ("foto.png", b"x", 422, "Formato não aceito"),
        ("vazio.md", b"  ", 422, "vazio"),
        ("grande.md", b"a" * (MAX_UPLOAD_BYTES + 1), 422, "5 MB"),
        ("a" * 210 + ".md", b"x", 422, "inválido"),
    ],
)
async def test_arquivo_ruim_e_recusado(
    client: TestClient,
    tenant: Tenant,
    queue: FakeQueue,
    name: str,
    content: bytes,
    status: int,
    message: str,
) -> None:
    login(client)

    response = upload(client, name, content)

    assert response.status_code == status
    assert message in response.json()["detail"]
    assert queue.documents == []


async def test_arquivo_repetido_e_avisado(client: TestClient, tenant: Tenant) -> None:
    login(client)
    upload(client)

    assert upload(client, name="outro-nome.md").status_code == 409


async def test_caminho_no_nome_do_arquivo_e_descartado(client: TestClient, tenant: Tenant) -> None:
    login(client)

    item = upload(client, name="seed/../../precos.md").json()

    assert (item["filename"], item["managed"]) == ("precos.md", False)


async def test_fila_fora_do_ar_nao_deixa_documento_preso(
    client: TestClient, tenant: Tenant, queue: FakeQueue
) -> None:
    login(client)
    queue.available = False

    assert upload(client).status_code == 503
    assert client.get("/api/documents").json() == []


async def test_apagar_documento(client: TestClient, tenant: Tenant, sessions: Sessions) -> None:
    login(client)
    mine = upload(client).json()["id"]
    async with sessions.begin() as session:
        from_seed = Document(tenant_id=tenant.id, title="S", filename="seed/s.md", content_hash="s")
        session.add(from_seed)

    assert client.delete(f"/api/documents/{mine}").status_code == 204
    assert client.delete(f"/api/documents/{mine}").status_code == 404
    assert client.delete(f"/api/documents/{from_seed.id}").status_code == 409


async def test_worker_processa_e_a_versao_nova_substitui_a_antiga(
    client: TestClient, tenant: Tenant, queue: FakeQueue, sessions: Sessions
) -> None:
    processor = DocumentProcessor(sessions, DocumentIngestor(sessions, FakeEmbedder()))
    login(client)

    upload(client, content=b"# Regras\n\nVersao 1.")
    await processor.process(queue.documents[-1])
    upload(client, content=b"# Regras novas\n\nVersao 2.")
    # Enquanto a nova não fica pronta, a antiga continua valendo
    assert {item["status"] for item in client.get("/api/documents").json()} == {"ready", "pending"}
    await processor.process(queue.documents[-1])
    await processor.process(queue.documents[-1])  # a fila pode entregar de novo

    (item,) = client.get("/api/documents").json()
    assert (item["title"], item["status"], item["chunks"]) == ("Regras novas", "ready", 1)
    async with sessions() as session:
        assert list(await session.scalars(select(Chunk.content))) == ["Regras novas\nVersao 2."]


async def test_falha_no_processamento_aparece_e_da_para_enviar_de_novo(
    client: TestClient, tenant: Tenant, queue: FakeQueue, sessions: Sessions
) -> None:
    processor = DocumentProcessor(sessions, DocumentIngestor(sessions, FakeEmbedder()))
    login(client)
    broken = b"isso nao e um pdf"

    upload(client, "tabela.pdf", broken)
    await processor.process(queue.documents[-1])

    (item,) = client.get("/api/documents").json()
    assert item["status"] == "failed"
    assert "ler o PDF" in item["error"]
    assert upload(client, "tabela.pdf", broken).status_code == 202


# --- conversas ---


async def add_conversation(
    sessions: Sessions,
    tenant: Tenant,
    chat: str,
    *texts: str,
    status: ConversationStatus = ConversationStatus.BOT,
) -> uuid.UUID:
    async with sessions.begin() as session:
        conversation = Conversation(
            tenant_id=tenant.id,
            channel="telegram",
            external_chat_id=chat,
            customer_name=f"Cliente {chat}",
            status=status,
        )
        session.add(conversation)
        await session.flush()
        for number, text in enumerate(texts):
            session.add(
                Message(
                    tenant_id=tenant.id,
                    conversation_id=conversation.id,
                    channel="telegram",
                    role=MessageRole.BOT if number % 2 else MessageRole.CUSTOMER,
                    content=text,
                    model="modelo" if number % 2 else None,
                )
            )
            await session.flush()
    return conversation.id


async def test_lista_conversas_pela_mensagem_mais_recente(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    await add_conversation(sessions, tenant, "1", "oi", "olá")
    await add_conversation(sessions, tenant, "2", "socorro", status=ConversationStatus.HUMAN)
    login(client)

    page = client.get("/api/conversations").json()
    waiting = client.get("/api/conversations", params={"status": "human"}).json()

    assert [item["last_message"] for item in page["items"]] == ["socorro", "olá"]
    assert page["has_more"] is False
    assert [item["customer_name"] for item in waiting["items"]] == ["Cliente 2"]


async def test_conversas_sao_paginadas(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    for number in range(PAGE_SIZE + 1):
        await add_conversation(sessions, tenant, str(number), "oi")
    login(client)

    first = client.get("/api/conversations").json()
    second = client.get("/api/conversations", params={"offset": PAGE_SIZE}).json()

    assert (len(first["items"]), first["has_more"]) == (PAGE_SIZE, True)
    assert (len(second["items"]), second["has_more"]) == (1, False)


async def test_detalhe_traz_as_mensagens_em_ordem(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    conversation_id = await add_conversation(sessions, tenant, "1", "um", "dois", "três")
    login(client)

    detail = client.get(f"/api/conversations/{conversation_id}").json()

    assert [item["content"] for item in detail["messages"]] == ["um", "dois", "três"]
    assert [item["model"] for item in detail["messages"]] == [None, "modelo", None]


# --- isolamento ---


async def test_um_negocio_nao_ve_nada_de_outro(
    client: TestClient, tenant: Tenant, sessions: Sessions
) -> None:
    other = await add_tenant(sessions, "b")
    conversation_id = await add_conversation(sessions, other, "1", "segredo")
    async with sessions.begin() as session:
        document = Document(
            tenant_id=other.id,
            title="Segredo",
            filename="s.md",
            content_hash="x",
            status=DocumentStatus.READY,
        )
        session.add(document)
    login(client)

    assert client.get("/api/documents").json() == []
    assert client.get("/api/conversations").json()["items"] == []
    assert client.get(f"/api/conversations/{conversation_id}").status_code == 404
    assert client.delete(f"/api/documents/{document.id}").status_code == 404
