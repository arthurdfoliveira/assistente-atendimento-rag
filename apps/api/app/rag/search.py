"""Busca híbrida: por significado e por palavras, combinadas.

Cada uma cobre a fraqueza da outra. O embedding entende que "parar o carro" é
estacionamento, mas se perde em "Aceita pix?". A busca por palavras acha "pix" na
hora, mas não liga carro a estacionamento.

A busca não decide se existe resposta. Medimos: perguntas sem resposta às vezes
ficam mais perto dos documentos do que perguntas com resposta, então um corte por
distância erraria para os dois lados. Quem decide é o agente, lendo os trechos.
"""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.telemetry import step
from app.rag.embeddings import Embedder
from app.repositories import chunks

# Quantos candidatos cada busca traz antes de combinar
CANDIDATES = 20
# O significado vale o dobro: foi o melhor em 25 perguntas (make eval-busca)
MEANING_WEIGHT = 2.0
WORDS_WEIGHT = 1.0
# Quantos trechos o agente recebe. São curtos (uns 45 tokens em média), então vale
# mandar alguns a mais: com 5, duas das 20 perguntas de evals/busca.yaml ficavam sem
# o trecho certo; com 8, nenhuma.
DEFAULT_LIMIT = 8
# Constante usual do RRF: suaviza a diferença entre as primeiras posições
RRF_K = 60


@dataclass(frozen=True)
class SearchHit:
    content: str
    # Para citar a fonte na resposta
    title: str
    filename: str


@dataclass(frozen=True)
class Rankings:
    """As duas listas, do melhor para o pior, antes de combinar."""

    by_meaning: Sequence[uuid.UUID]
    by_words: Sequence[uuid.UUID]

    def combined(self) -> list[uuid.UUID]:
        return fuse((MEANING_WEIGHT, self.by_meaning), (WORDS_WEIGHT, self.by_words))


def fuse[T: Hashable](*rankings: tuple[float, Sequence[T]]) -> list[T]:
    """Reciprocal Rank Fusion: soma peso / (K + posição) de cada lista.

    Usa a posição, e não a nota, porque distância entre vetores e contagem de
    palavras não estão na mesma escala.
    """
    scores: defaultdict[T, float] = defaultdict(float)
    for weight, ranking in rankings:
        for position, item in enumerate(ranking, start=1):
            scores[item] += weight / (RRF_K + position)
    return sorted(scores, key=lambda item: scores[item], reverse=True)


class DocumentSearch:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], embedder: Embedder) -> None:
        self._sessions = sessions
        self._embedder = embedder

    async def search(
        self, tenant_id: uuid.UUID, question: str, limit: int = DEFAULT_LIMIT
    ) -> list[SearchHit]:
        if not question.strip():
            return []
        # Usa a CPU por alguns milissegundos: em outra thread, não trava os demais
        with step("embedding"):
            (embedding,) = await asyncio.to_thread(self._embedder.embed, [question])
        with step("busca no banco"):
            async with self._sessions() as session:
                rankings = await rank(session, tenant_id, question, embedding)
                best = rankings.combined()[:limit]
                found = await chunks.load(session, best)
        return [
            SearchHit(content=chunk.content, title=document.title, filename=document.filename)
            for chunk, document in (found[chunk_id] for chunk_id in best)
        ]


async def rank(
    session: AsyncSession, tenant_id: uuid.UUID, question: str, embedding: Sequence[float]
) -> Rankings:
    return Rankings(
        by_meaning=await chunks.rank_by_meaning(session, tenant_id, embedding, CANDIDATES),
        by_words=await chunks.rank_by_words(session, tenant_id, question, CANDIDATES),
    )
