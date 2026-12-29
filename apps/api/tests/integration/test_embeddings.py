"""O modelo de embedding de verdade. Baixa uns 130 MB na primeira vez."""

import math
from pathlib import Path

import pytest
from tokenizers import Tokenizer

from app.core.config import Settings
from app.models import EMBEDDING_DIM
from app.rag.embeddings import TOKENIZER_FILE, LocalEmbedder, download
from app.rag.tokenizer import END, START

REPO = Path(__file__).parents[4]
ODD_TEXTS = [
    "",
    "   ",
    "ção  ñ  ü",
    "🏋️ oi 😀",
    "R$ 1.299,90\t10 %",
    "a\u00a0b\u202fc",
    "\uff11\uff12\uff13 \uff21\uff22 \ufb01",
    "日本語 عربي АБВ",
    "e\u0301 \u200b z",
    "x" * 300,
]


@pytest.fixture(scope="module")
def cache_dir() -> str:
    return Settings(app_env="test").embedding_cache_dir


@pytest.fixture(scope="module")
def embedder(cache_dir: str) -> LocalEmbedder:
    return LocalEmbedder(cache_dir)


def test_corta_igual_a_biblioteca_original(embedder: LocalEmbedder, cache_dir: str) -> None:
    original = Tokenizer.from_file(str(download(cache_dir) / TOKENIZER_FILE))
    original.no_truncation()
    files = [*REPO.glob("seed/**/*.md"), *REPO.glob("evals/*.yaml"), *REPO.glob("docs/*.md")]
    texts = [line for file in files for line in file.read_text().splitlines()] + ODD_TEXTS
    assert len(texts) > 500

    different = [
        text
        for text in texts
        if original.encode(text).ids != [START, *embedder._tokenizer.encode(text), END]
    ]
    assert different == []


def test_perguntas_parecidas_ficam_perto(embedder: LocalEmbedder) -> None:
    parking, similar, other = embedder.embed(
        ["tem estacionamento?", "onde deixo o carro?", "qual o preço do plano?"]
    )

    assert len(parking) == EMBEDDING_DIM
    assert math.isclose(math.hypot(*parking), 1, abs_tol=1e-5)
    assert math.sumprod(parking, similar) > math.sumprod(parking, other)


def test_texto_enorme_e_contado_inteiro_e_nao_quebra(embedder: LocalEmbedder) -> None:
    text = "palavra " * 1000

    assert embedder.count_tokens(text) > 1000
    assert len(embedder.embed([text])[0]) == EMBEDDING_DIM
