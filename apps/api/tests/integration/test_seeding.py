"""Seed e ingestão contra o Postgres real, com um embedding falso e previsível."""

from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import create_engine, create_session_factory
from app.models import (
    EMBEDDING_DIM,
    Booking,
    Chunk,
    Document,
    DocumentStatus,
    Resource,
    Slot,
    Tenant,
)
from app.rag.extraction import DocumentError
from app.rag.ingestion import DocumentIngestor
from app.services.seeding import SeedReport, seed

Sessions = async_sessionmaker[AsyncSession]

CONFIG = """
name: {name}
description: uma barbearia
tone: Direto
timezone: America/Sao_Paulo
human_support_hours: [{{days: [seg], opens: "09:00", closes: "18:00"}}]
resource_types: [{{key: barbeiro, label: barbeiro, booking_label: corte}}]
resources:
{resources}
"""
RESOURCE = """
  - {{type: barbeiro, name: {name}, capacity: {capacity}, duration_minutes: 30,
     schedule: [{{days: [seg], starts_at: ["09:00"]}}]}}
"""


class FakeEmbedder:
    max_tokens = 20

    def __init__(self, name: str = "falso-v1") -> None:
        self.name = name
        self.embedded: list[str] = []

    def count_tokens(self, text: str) -> int:
        return len(text.split())

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded.extend(texts)
        return [[float(len(text))] * EMBEDDING_DIM for text in texts]


class Workspace:
    """Uma pasta de seed em disco, com atalhos para alterá-la e carregá-la."""

    def __init__(self, folder: Path, sessions: Sessions) -> None:
        self.folder = folder
        self.sessions = sessions
        self.embedder = FakeEmbedder()
        (folder / "docs").mkdir()
        self.configure()
        self.write("precos.md", "# Preços\n\nCorte: R$ 40.")

    def configure(self, name: str = "Barbearia", **capacities: int) -> None:
        resources = "".join(
            RESOURCE.format(name=key, capacity=value)
            for key, value in (capacities or {"João": 1}).items()
        )
        config = CONFIG.format(name=name, resources=resources)
        (self.folder / "negocio.yaml").write_text(config, encoding="utf-8")

    def write(self, filename: str, content: str) -> None:
        (self.folder / "docs" / filename).write_text(content, encoding="utf-8")

    async def load(self) -> SeedReport:
        ingestor = DocumentIngestor(self.sessions, self.embedder)
        return await seed(self.sessions, ingestor, "teste", self.folder)

    async def contents(self) -> list[str]:
        async with self.sessions() as session:
            query = select(Chunk.content).join(Document).order_by(Document.filename, Chunk.position)
            return list((await session.scalars(query)).all())

    async def resources(self) -> dict[str, Resource]:
        async with self.sessions() as session:
            return {item.name: item for item in await session.scalars(select(Resource))}


@pytest.fixture
async def sessions(migrated_url: str) -> AsyncIterator[Sessions]:
    engine = create_engine(migrated_url)
    yield create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE tenants CASCADE"))
    await engine.dispose()


@pytest.fixture
def workspace(tmp_path: Path, sessions: Sessions) -> Workspace:
    return Workspace(tmp_path, sessions)


async def test_carrega_negocio_recursos_e_documentos(workspace: Workspace) -> None:
    report = await workspace.load()

    assert [item.status for item in report.ingested] == ["created"]
    assert await workspace.contents() == ["Preços\nCorte: R$ 40."]
    async with workspace.sessions() as session:
        tenant = (await session.scalars(select(Tenant))).one()
        document = (await session.scalars(select(Document))).one()
    assert tenant.name == "Barbearia"
    assert tenant.config["timezone"] == "America/Sao_Paulo"
    assert tenant.config["human_support_hours"][0]["opens"] == "09:00:00"
    assert (document.title, document.status) == ("Preços", DocumentStatus.READY)
    resource = (await workspace.resources())["João"]
    assert resource.details["schedule"] == [{"days": ["seg"], "starts_at": ["09:00:00"]}]


async def test_rodar_de_novo_nao_muda_nada_nem_recalcula(workspace: Workspace) -> None:
    await workspace.load()
    resource_id = (await workspace.resources())["João"].id

    report = await workspace.load()

    assert [item.status for item in report.ingested] == ["unchanged"]
    assert len(workspace.embedder.embedded) == 1
    assert len(await workspace.contents()) == 1
    assert (await workspace.resources())["João"].id == resource_id


async def test_documento_alterado_substitui_o_anterior(workspace: Workspace) -> None:
    await workspace.load()
    workspace.write("precos.md", "# Preços\n\nCorte: R$ 50.")

    report = await workspace.load()

    assert [item.status for item in report.ingested] == ["updated"]
    assert await workspace.contents() == ["Preços\nCorte: R$ 50."]


async def test_trocar_de_modelo_refaz_os_embeddings(workspace: Workspace) -> None:
    await workspace.load()
    workspace.embedder = FakeEmbedder("falso-v2")

    report = await workspace.load()

    assert [item.status for item in report.ingested] == ["updated"]


async def test_o_que_sai_da_pasta_sai_do_banco(workspace: Workspace) -> None:
    workspace.configure(João=1, Pedro=1)
    workspace.write("extra.md", "# Extra\n\nTexto.")
    await workspace.load()
    async with workspace.sessions.begin() as session:
        tenant = (await session.scalars(select(Tenant))).one()
        # Enviado pelo painel: o seed não pode apagar
        session.add(
            Document(tenant_id=tenant.id, title="P", filename="painel.md", content_hash="x")
        )

    workspace.configure(João=3)
    (workspace.folder / "docs" / "extra.md").unlink()
    report = await workspace.load()

    assert sorted(report.removed) == ["Pedro", "seed/extra.md"]
    assert {name: item.capacity for name, item in (await workspace.resources()).items()} == {
        "João": 3
    }
    async with workspace.sessions() as session:
        filenames = set((await session.scalars(select(Document.filename))).all())
    assert filenames == {"seed/precos.md", "painel.md"}


async def test_recurso_com_reserva_nao_e_apagado(workspace: Workspace) -> None:
    await workspace.load()
    resource = (await workspace.resources())["João"]
    async with workspace.sessions.begin() as session:
        slot = Slot(
            tenant_id=resource.tenant_id,
            resource_id=resource.id,
            starts_at=resource.created_at,
            ends_at=resource.created_at.replace(year=resource.created_at.year + 1),
        )
        session.add(slot)
        await session.flush()
        session.add(
            Booking(
                tenant_id=resource.tenant_id,
                slot_id=slot.id,
                channel="telegram",
                external_chat_id="1",
                customer_name="Maria",
            )
        )

    workspace.configure(Pedro=1)
    report = await workspace.load()

    assert report.removed == []
    assert set(await workspace.resources()) == {"João", "Pedro"}


async def test_documento_invalido_mantem_a_versao_anterior(workspace: Workspace) -> None:
    await workspace.load()
    workspace.write("precos.md", "   ")

    with pytest.raises(DocumentError):
        await workspace.load()

    assert await workspace.contents() == ["Preços\nCorte: R$ 40."]
