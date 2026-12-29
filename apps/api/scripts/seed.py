"""Carrega uma pasta de seed no banco.

Uso (pela raiz do repositório):
    make seed                  # seed/academia
    make seed NICHO=barbearia  # seed/barbearia
"""

import argparse
import asyncio
import sys
from pathlib import Path

from pydantic import ValidationError

from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.rag.embeddings import LocalEmbedder
from app.rag.extraction import DocumentError
from app.rag.ingestion import DocumentIngestor
from app.services.seeding import seed

STATUS = {"created": "novo", "updated": "atualizado", "unchanged": "sem mudança"}


async def run(folder: Path) -> None:
    settings = Settings()
    print("Carregando o modelo de embedding (na primeira vez, baixa uns 130 MB)...", flush=True)
    embedder = LocalEmbedder(settings.embedding_cache_dir)
    engine = create_engine(settings.database_url)
    try:
        sessions = create_session_factory(engine)
        report = await seed(
            sessions, DocumentIngestor(sessions, embedder), settings.tenant_slug, folder
        )
    finally:
        await engine.dispose()

    print(f"{report.business}: {report.resources} recursos")
    for item in report.ingested:
        detail = f", {item.chunks} trechos" if item.chunks else ""
        print(f"  {item.filename}: {STATUS[item.status]}{detail}")
    for name in report.removed:
        print(f"  {name}: removido")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder: Path = parser.parse_args().folder

    if not (folder / "negocio.yaml").is_file() or not (folder / "docs").is_dir():
        print(f"Erro: {folder} precisa ter negocio.yaml e a pasta docs/.", file=sys.stderr)
        return 1
    try:
        asyncio.run(run(folder))
    except (ValidationError, DocumentError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
