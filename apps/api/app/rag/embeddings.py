"""Embeddings: transformam texto em números que representam o significado."""

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np
import onnxruntime  # type: ignore[import-untyped]
from huggingface_hub import snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError

from app.rag.tokenizer import END, START, load_tokenizer

MODEL_FILE = "onnx/model_quantized.onnx"
TOKENIZER_FILE = "tokenizer.json"
# Versão fixa: o arquivo não muda sozinho entre um deploy e outro
REVISION = "2c4055b12046f11709e9df2c122e59ffbdc2f900"


class Embedder(Protocol):
    name: str
    max_tokens: int

    def count_tokens(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class LocalEmbedder:
    """Modelo local, sem custo e sem mandar o texto para fora.

    É a versão compactada (int8) do modelo do ADR 001: acertou o mesmo que a
    original na nossa comparação, com menos memória.
    """

    name = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
    max_tokens = 128

    def __init__(self, cache_dir: str) -> None:
        folder = download(cache_dir)
        self._tokenizer = load_tokenizer(
            folder / TOKENIZER_FILE, Path(cache_dir) / f"tokenizer-{REVISION[:12]}.model"
        )
        options = onnxruntime.SessionOptions()
        # Uma pergunta leva milissegundos em um núcleo só, e a reserva de memória que o
        # onnxruntime faz para ganhar tempo não compensa em um servidor pequeno
        options.intra_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self._session = onnxruntime.InferenceSession(
            str(folder / MODEL_FILE), options, providers=["CPUExecutionProvider"]
        )

    def count_tokens(self, text: str) -> int:
        """Sem cortar no limite, e com as marcas de começo e fim."""
        return len(self._tokenizer.encode(text)) + 2

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        # Um por vez: a memória do pico não cresce com o documento, e o resultado de um
        # trecho não depende dos vizinhos (o modelo compactado arredonda por lote)
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        pieces = self._tokenizer.encode(text)[: self.max_tokens - 2]
        ids = np.array([[START, *pieces, END]], dtype=np.int64)
        inputs = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "token_type_ids": np.zeros_like(ids),
        }
        (tokens, *_) = self._session.run(None, inputs)
        # O significado do texto é a média dos pedaços dele
        mean = np.asarray(tokens)[0].mean(axis=0)
        vector: list[float] = (mean / np.linalg.norm(mean)).tolist()
        return vector


def download(cache_dir: str) -> Path:
    """A pasta do modelo. Baixa só na primeira vez, e depois nem consulta a internet."""

    def fetch(*, offline: bool) -> Path:
        return Path(
            snapshot_download(
                LocalEmbedder.name,
                revision=REVISION,
                cache_dir=cache_dir,
                allow_patterns=[MODEL_FILE, TOKENIZER_FILE],
                local_files_only=offline,
            )
        )

    try:
        folder = fetch(offline=True)
    except LocalEntryNotFoundError:
        return fetch(offline=False)
    complete = (folder / MODEL_FILE).exists() and (folder / TOKENIZER_FILE).exists()
    return folder if complete else fetch(offline=False)
