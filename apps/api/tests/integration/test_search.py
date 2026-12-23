"""Busca híbrida no Postgres real, com vetores escolhidos à mão."""

from collections.abc import AsyncIterator, Sequence

import pytest
from sqlalchemy import text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import create_engine, create_session_factory
from app.models import EMBEDDING_DIM, Document, DocumentStatus, Tenant
from app.rag.search import DocumentSearch, rank
from app.repositories import documents

Sessions = async_sessionmaker[AsyncSession]


def vector(*values: float) -> list[float]:
    return [*values, *[0.0] * (EMBEDDING_DIM - len(values))]


class FakeEmbedder:
    """Toda pergunta "significa" o mesmo: o eixo 1."""

    name = "falso"
    max_tokens = 128

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector(1.0) for _ in texts]


CHUNKS = [
    ("Há 20 vagas para carros.", vector(1.0, 0.1)),
    ("Aceitamos Pix e cartão.", vector(0.0, 1.0)),
    ("A musculação é livre às 18h.", vector(0.1, 1.0)),
]


@pytest.fixture
async def sessions(migrated_url: str) -> AsyncIterator[Sessions]:
    engine = create_engine(migrated_url)
    yield create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE tenants CASCADE"))
    await engine.dispose()


async def add_tenant(
    sessions: Sessions, slug: str, chunks: Sequence[tuple[str, list[float]]]
) -> Tenant:
    async with sessions.begin() as session:
        tenant = Tenant(slug=slug, name=slug)
        session.add(tenant)
        await session.flush()
        document = Document(
            tenant_id=tenant.id, title="Guia", filename=f"{slug}.md", content_hash=slug
        )
        await documents.add(session, document, chunks)
    return tenant


@pytest.fixture
async def tenant(sessions: Sessions) -> Tenant:
    return await add_tenant(sessions, "negocio", CHUNKS)


@pytest.fixture
def search(sessions: Sessions) -> DocumentSearch:
    return DocumentSearch(sessions, FakeEmbedder())


async def test_acha_pelo_significado_sem_palavra_em_comum(
    search: DocumentSearch, tenant: Tenant
) -> None:
    hits = await search.search(tenant.id, "onde estaciono?")

    assert hits[0].content == "Há 20 vagas para carros."
    assert (hits[0].title, hits[0].filename) == ("Guia", "negocio.md")


@pytest.mark.parametrize("question", ["aceita pix?", "PIX", "tem como pagar no pix hoje"])
async def test_palavra_exata_sobe_mesmo_longe_no_significado(
    search: DocumentSearch, tenant: Tenant, question: str
) -> None:
    hits = await search.search(tenant.id, question)

    # Só pelo significado, a primeira seria a das vagas
    assert hits[0].content == "Aceitamos Pix e cartão."


@pytest.mark.parametrize("word", ["musculação", "musculacao", "MUSCULAÇÃO"])
async def test_acento_e_maiuscula_nao_importam(
    sessions: Sessions, tenant: Tenant, word: str
) -> None:
    async with sessions() as session:
        rankings = await rank(session, tenant.id, word, vector(1.0))

    assert len(rankings.by_words) == 1


async def test_um_negocio_nao_ve_os_trechos_de_outro(
    search: DocumentSearch, sessions: Sessions, tenant: Tenant
) -> None:
    other = await add_tenant(sessions, "outro", [("Pix só no outro.", vector(1.0))])

    mine = await search.search(tenant.id, "pix")
    theirs = await search.search(other.id, "pix")

    assert all(hit.filename == "negocio.md" for hit in mine)
    assert [hit.content for hit in theirs] == ["Pix só no outro."]


async def test_documento_que_nao_esta_pronto_fica_fora(
    search: DocumentSearch, sessions: Sessions, tenant: Tenant
) -> None:
    async with sessions.begin() as session:
        await session.execute(update(Document).values(status=DocumentStatus.FAILED))

    assert await search.search(tenant.id, "pix") == []


async def test_respeita_o_limite(search: DocumentSearch, tenant: Tenant) -> None:
    assert len(await search.search(tenant.id, "pix", limit=1)) == 1


@pytest.mark.parametrize("question", ["", "   \n"])
async def test_pergunta_vazia_nao_busca(
    search: DocumentSearch, tenant: Tenant, question: str
) -> None:
    assert await search.search(tenant.id, question) == []


@pytest.mark.parametrize(
    "question",
    [
        "🙂🙂",
        "???",
        "e a de o",
        "a & b | !c <-> 'd'",
        "http://x.com/?a=1&b=2",
        "\\",
        "'); DROP TABLE",
    ],
)
async def test_texto_estranho_nao_quebra(
    search: DocumentSearch, tenant: Tenant, question: str
) -> None:
    assert len(await search.search(tenant.id, question)) == 3
