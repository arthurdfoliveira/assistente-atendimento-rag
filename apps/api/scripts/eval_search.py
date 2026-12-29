"""Mede a busca com as perguntas dos evals que têm resposta em documento.

Confere só se o documento certo foi encontrado, sem LLM: não gasta cota.

Uso (pela raiz do repositório):
    make eval-busca
"""

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.rag.embeddings import Embedder, LocalEmbedder
from app.rag.search import DEFAULT_LIMIT, rank
from app.repositories import chunks, tenants
from app.services.seeding import SEED_PREFIX

# O último é o que o agente recebe
CUTS = (1, 3, 5, DEFAULT_LIMIT)


def is_found(ranking: Sequence[str], sources: Sequence[str], cut: int) -> bool:
    return any(filename.removeprefix(SEED_PREFIX) in sources for filename in ranking[:cut])


def load_questions(path: Path) -> list[dict[str, Any]]:
    questions = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [question for question in questions if question["acao"] == "responder"]


async def run(name: str, questions: Sequence[dict[str, Any]], embedder: Embedder) -> None:
    settings = Settings()
    vectors = embedder.embed([question["pergunta"] for question in questions])

    results: dict[str, list[list[str]]] = {"significado": [], "palavras": [], "híbrida": []}
    engine = create_engine(settings.database_url)
    try:
        async with create_session_factory(engine).begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
            for question, vector in zip(questions, vectors, strict=True):
                rankings = await rank(session, tenant.id, question["pergunta"], vector)
                combined = rankings.combined()
                found = await chunks.load(session, combined)
                for kind, ids in (
                    ("significado", rankings.by_meaning),
                    ("palavras", rankings.by_words),
                    ("híbrida", combined),
                ):
                    results[kind].append([found[chunk_id][1].filename for chunk_id in ids])
    finally:
        await engine.dispose()

    print(f"\n{name}: documento certo encontrado, em {len(questions)} perguntas\n")
    print("busca         " + "".join(f"top {cut:<6}" for cut in CUTS))
    for kind, rows in results.items():
        totals = [
            sum(
                is_found(row, question["fontes"], cut)
                for question, row in zip(questions, rows, strict=True)
            )
            for cut in CUTS
        ]
        print(f"{kind:<14}" + "".join(f"{total:<10}" for total in totals))

    print("\nFora do 1º lugar na híbrida:")
    for question, row in zip(questions, results["híbrida"], strict=True):
        if not is_found(row, question["fontes"], 1):
            where = next(
                (n for n in range(1, len(row) + 1) if is_found(row, question["fontes"], n)), None
            )
            print(f"  {question['id']}: {question['pergunta']} (posição: {where or 'não achou'})")


async def main(paths: Sequence[Path]) -> None:
    embedder = LocalEmbedder(Settings().embedding_cache_dir)
    for path in paths:
        await run(path.name, load_questions(path), embedder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", type=Path, nargs="+")
    asyncio.run(main(parser.parse_args().questions))
