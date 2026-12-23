"""Embeddings: transformam texto em números que representam o significado."""

from collections.abc import Sequence
from typing import Any, Protocol

from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

from app.models import EMBEDDING_DIM


class Embedder(Protocol):
    name: str
    max_tokens: int

    def count_tokens(self, text: str) -> int: ...

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class FastEmbedder:
    """Modelo local, sem custo e sem mandar o texto para fora.

    É a versão compactada (int8) do modelo do ADR 001: acertou o mesmo que a
    original na nossa comparação, com menos memória.
    """

    name = "Xenova/paraphrase-multilingual-MiniLM-L12-v2"
    max_tokens = 128

    def __init__(self, cache_dir: str) -> None:
        if all(model["model"] != self.name for model in TextEmbedding.list_supported_models()):
            TextEmbedding.add_custom_model(
                model=self.name,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=self.name),
                dim=EMBEDDING_DIM,
                model_file="onnx/model_quantized.onnx",
            )
        self._model = TextEmbedding(self.name, cache_dir=cache_dir)
        # O fastembed não declara este atributo nos tipos
        onnx_model: Any = self._model.model
        self._tokenizer = onnx_model.tokenizer

    def count_tokens(self, text: str) -> int:
        # O tokenizador corta no limite e guarda a sobra em `overflowing`. Contar
        # só o começo faria todo texto parecer caber.
        encoding = self._tokenizer.encode(text)
        return len(encoding.ids) + sum(len(rest.ids) for rest in encoding.overflowing)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)]
