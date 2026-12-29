"""Carrega uma pasta de seed no banco: a configuração do negócio e os documentos.

Trocar de nicho é apontar para outra pasta. O banco fica igual a ela: o que saiu
da pasta sai do banco.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.rag.ingestion import DocumentIngestor, IngestResult
from app.repositories import documents, resources, tenants
from app.schemas.business import Brand, BusinessConfig
from app.services import slots

# Separa os documentos do seed dos enviados pelo painel, que o seed não pode apagar
SEED_PREFIX = "seed/"


@dataclass(frozen=True)
class SeedReport:
    business: str
    resources: int
    ingested: Sequence[IngestResult]
    removed: Sequence[str]


def load_config(path: Path) -> BusinessConfig:
    return BusinessConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


async def seed(
    sessions: async_sessionmaker[AsyncSession],
    ingestor: DocumentIngestor,
    tenant_slug: str,
    folder: Path,
) -> SeedReport:
    config = load_config(folder / "negocio.yaml")
    if (logo := folder / "logo.svg").is_file():
        # Pelo construtor, para conferir o tamanho
        config.brand = Brand(
            **config.brand.model_dump(exclude={"logo"}), logo=logo.read_text(encoding="utf-8")
        )
    files = sorted(path for path in (folder / "docs").iterdir() if path.is_file())

    async with sessions.begin() as session:
        tenant = await tenants.get_or_create(session, tenant_slug)
        tenant.name = config.name
        # Os recursos têm tabela própria: guardá-los aqui também criaria duas versões
        tenant.config = config.model_dump(mode="json", exclude={"name", "resources"})
        for resource in config.resources:
            await resources.upsert(session, tenant.id, resource)
        removed = list(
            await resources.delete_missing(
                session, tenant.id, keep=[(item.type, item.name) for item in config.resources]
            )
        )
        await session.flush()
        await slots.refresh(session, tenant)
        removed += await documents.delete_missing(
            session, tenant.id, SEED_PREFIX, keep=[SEED_PREFIX + path.name for path in files]
        )

    ingested = [
        await ingestor.ingest(tenant.id, SEED_PREFIX + path.name, path.read_bytes())
        for path in files
    ]
    return SeedReport(config.name, len(config.resources), ingested, removed)
