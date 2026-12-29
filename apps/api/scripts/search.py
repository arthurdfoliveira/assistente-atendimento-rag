"""Mostra os trechos que a busca encontra para uma pergunta.

Uso (pela raiz do repositório):
    make busca Q="tem estacionamento?"
"""

import argparse
import asyncio

from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.rag.embeddings import LocalEmbedder
from app.rag.search import DocumentSearch
from app.repositories import tenants


async def run(question: str) -> None:
    settings = Settings()
    embedder = LocalEmbedder(settings.embedding_cache_dir)
    engine = create_engine(settings.database_url)
    try:
        sessions = create_session_factory(engine)
        async with sessions.begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
        hits = await DocumentSearch(sessions, embedder).search(tenant.id, question)
    finally:
        await engine.dispose()

    if not hits:
        print("Nada encontrado. Já rodou `make seed`?")
    for position, hit in enumerate(hits, start=1):
        print(f"\n{position}. {hit.filename}")
        print("\n".join(f"   {line}" for line in hit.content.splitlines()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    asyncio.run(run(parser.parse_args().question))
